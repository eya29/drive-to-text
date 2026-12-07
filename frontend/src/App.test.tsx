/** The whole flow, through the page as a user sees it, with a fake API the test drives. */

import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App, LEAVE_RUNNING_BATCH_MESSAGE } from "./App";
import { ApiError, type ApiClient } from "./api/client";
import type { BatchExport, DriveFile, FileResult, FolderListing, OcrLanguage } from "./api/types";
import { NO_FILE_MESSAGE, NO_LANGUAGE_MESSAGE } from "./components/FilesScreen";
import { COPY_REFUSED_MESSAGE } from "./components/CopyButton";
import { NO_EXPORT_HINT } from "./components/ResultsScreen";
import { batchExport, done, driveFile, failed, listing, update } from "./test/fixtures";

const FOLDER_URL = "https://drive.google.com/drive/folders/1Folder";
const INVOICE = driveFile("invoice");
const SCAN = driveFile("scan", "image/png", 2_500_000);
const LISTING = listing([INVOICE, SCAN], 3);

interface BatchCall {
  files: DriveFile[];
  languages: OcrLanguage[];
  signal: AbortSignal | undefined;
}

/** Answers like the API, one step at a time, when the test says so. */
class FakeApi implements ApiClient {
  listing: FolderListing | ApiError = LISTING;
  batches: BatchCall[] = [];
  private onFile: (result: FileResult) => void = () => undefined;
  private finish: (value: BatchExport) => void = () => undefined;
  private fail: (error: unknown) => void = () => undefined;

  listFolder() {
    return this.listing instanceof ApiError
      ? Promise.reject(this.listing)
      : Promise.resolve(this.listing);
  }

  checkReadiness() {
    return Promise.resolve({ status: "ready" as const, detail: null });
  }

  runBatch(
    files: DriveFile[],
    languages: OcrLanguage[],
    onFile: (result: FileResult) => void,
    signal?: AbortSignal,
  ) {
    this.batches.push({ files, languages, signal });
    this.onFile = onFile;
    return new Promise<BatchExport>((resolve, reject) => {
      this.finish = resolve;
      this.fail = reject;
      signal?.addEventListener("abort", () => {
        reject(new DOMException("aborted", "AbortError"));
      });
    });
  }

  async send(...results: FileResult[]) {
    await act(async () => {
      for (const result of results) this.onFile(result);
      await Promise.resolve();
    });
  }

  async complete(results: FileResult[]) {
    await act(async () => {
      this.finish(batchExport(results));
      await Promise.resolve();
    });
  }

  async refuse(error: ApiError) {
    await act(async () => {
      this.fail(error);
      await Promise.resolve();
    });
  }
}

async function openFolder(api = new FakeApi()) {
  const user = userEvent.setup();
  render(<App api={api} />);
  await user.type(screen.getByLabelText("Folder link"), FOLDER_URL);
  await user.click(screen.getByRole("button", { name: /list files/i }));
  return { api, user };
}

async function startBatch(api = new FakeApi()) {
  const opened = await openFolder(api);
  await opened.user.click(screen.getByRole("button", { name: /extract text/i }));
  await api.send(update(INVOICE.id, "pending"), update(SCAN.id, "pending"));
  return opened;
}

describe("the start screen", () => {
  it("says when OCR is ready", async () => {
    render(<App api={new FakeApi()} />);

    expect(await screen.findByText("OCR ready · ara · fra · eng")).toBeInTheDocument();
  });

  it("shows the API's message when a folder can't be listed", async () => {
    const api = new FakeApi();
    api.listing = new ApiError("This folder doesn't exist or isn't shared publicly.", 404);

    await openFolder(api);

    expect(await screen.findByRole("alert")).toHaveTextContent("isn't shared publicly");
    expect(screen.getByLabelText("Folder link")).toHaveAttribute("aria-invalid", "true");
  });

  it("sends a link pasted without https://, which the API accepts", async () => {
    const user = userEvent.setup();
    render(<App api={new FakeApi()} />);

    await user.type(screen.getByLabelText("Folder link"), "drive.google.com/drive/folders/1Folder");
    await user.click(screen.getByRole("button", { name: /list files/i }));

    expect(await screen.findByRole("heading", { name: "Client documents" })).toBeInTheDocument();
  });
});

describe("the file list", () => {
  it("lists the folder's files, all selected, and what was set aside", async () => {
    await openFolder();

    expect(screen.getByRole("heading", { name: "Client documents" })).toBeInTheDocument();
    expect(screen.getByText(/3 set aside/)).toBeInTheDocument();
    expect(screen.getByLabelText(`Select ${INVOICE.name}`)).toBeChecked();
    expect(screen.getByLabelText(`Select ${SCAN.name}`)).toBeChecked();
    expect(screen.getByText("2 files selected")).toBeInTheDocument();
    expect(screen.getByText("2.5 MB in total")).toBeInTheDocument();
  });

  it("selects files one by one and all at once", async () => {
    const { user } = await openFolder();
    const selectAll = screen.getByLabelText("Select all files shown");

    await user.click(screen.getByLabelText(`Select ${INVOICE.name}`));
    expect(screen.getByText("1 file selected")).toBeInTheDocument();
    expect(selectAll).toHaveProperty("indeterminate", true);

    await user.click(selectAll);
    expect(screen.getByText("2 files selected")).toBeInTheDocument();

    await user.click(selectAll);
    expect(screen.getByText("0 files selected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /extract text/i })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(NO_FILE_MESSAGE);
  });

  it("filters the list to images, and Select all acts on the files shown", async () => {
    const { user } = await openFolder();

    await user.click(screen.getByRole("button", { name: /images/i }));
    await user.click(screen.getByLabelText("Select all files shown"));

    expect(screen.queryByText(INVOICE.name)).not.toBeInTheDocument();
    expect(screen.getByText("1 file selected")).toBeInTheDocument(); // the PDF stays selected
  });

  it("says when selected files are hidden by the filter, since they are read too", async () => {
    const { api, user } = await openFolder();

    await user.click(screen.getByRole("button", { name: /pdf/i }));
    expect(screen.getByText(/1 not shown by the filter/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /extract text/i }));
    expect(api.batches[0]?.files).toEqual([INVOICE, SCAN]);
  });

  it("needs at least one OCR language", async () => {
    const { user } = await openFolder();

    for (const name of ["العربية", "Français", "English"])
      await user.click(screen.getByRole("button", { name }));

    expect(screen.getByRole("button", { name: /extract text/i })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(NO_LANGUAGE_MESSAGE);
  });

  it("sends only the selected files and languages", async () => {
    const { api, user } = await openFolder();

    await user.click(screen.getByLabelText(`Select ${SCAN.name}`));
    await user.click(screen.getByRole("button", { name: "Français" }));
    await user.click(screen.getByRole("button", { name: /extract text/i }));

    expect(api.batches[0]?.files).toEqual([INVOICE]);
    expect(api.batches[0]?.languages).toEqual(["ara", "eng"]);
  });

  it("stays on the list and shows why when the API refuses the batch", async () => {
    const { api, user } = await openFolder();

    await user.click(screen.getByRole("button", { name: /extract text/i }));
    await api.refuse(new ApiError("101 files were selected.", 400));

    expect(screen.getByRole("alert")).toHaveTextContent("101 files were selected.");
    expect(screen.getByRole("heading", { name: "Client documents" })).toBeInTheDocument();
  });

  it.each([
    ["the selection", "checkbox", `Select ${SCAN.name}`],
    ["the languages", "button", "English"],
  ] as const)("drops the API's refusal once the user changes %s", async (_, role, name) => {
    const { api, user } = await openFolder();
    await user.click(screen.getByRole("button", { name: /extract text/i }));
    await api.refuse(new ApiError("101 files were selected.", 400));

    await user.click(screen.getByRole(role, { name }));

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

/** The progress row of the file with this name. */
function statusRow(name: string) {
  const item = within(screen.getByRole("list", { name: "Files" }))
    .getByText(name)
    .closest("li");
  if (item === null) throw new Error(`No progress row for ${name}`);
  return within(item);
}

describe("the batch", () => {
  it("shows each file's status as it changes", async () => {
    const { api } = await startBatch();
    const row = statusRow;

    expect(row(INVOICE.name).getByText("Pending")).toBeInTheDocument();
    expect(row(SCAN.name).getByText("Pending")).toBeInTheDocument();

    await api.send(done(INVOICE.id, "Invoice 42"), failed(SCAN.id, "This image is too large."));

    expect(row("invoice.pdf").getByText("Done")).toBeInTheDocument();
    expect(row("invoice.pdf").getByRole("button", { name: /view text/i })).toBeInTheDocument();
    expect(row("scan.pdf").getByText("Failed")).toBeInTheDocument();
    expect(row("scan.pdf").getByText("This image is too large.")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "2");
  });

  it("opens the results when the batch completes, with the text of the first file read", async () => {
    const { api } = await startBatch();
    const results = [done(INVOICE.id, "Invoice 42"), failed(SCAN.id, "This image is too large.")];

    await api.send(...results);
    await api.complete(results);

    expect(screen.getByRole("heading", { name: "1 of 2 files read" })).toBeInTheDocument();
    expect(screen.getByText("Invoice 42")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /download json/i })).toBeEnabled();
  });

  it("shows a failed file's message for the user", async () => {
    const { api, user } = await startBatch();
    const results = [done(INVOICE.id, "Invoice 42"), failed(SCAN.id, "This image is too large.")];
    await api.complete(results);

    await user.click(screen.getByRole("button", { name: /scan\.pdf/ }));

    expect(screen.getByRole("alert")).toHaveTextContent("This image is too large.");
  });

  it("stops the batch, keeps what was read, and offers no partial export", async () => {
    const { api, user } = await startBatch();
    await api.send(done(INVOICE.id, "Invoice 42"));

    await user.click(screen.getByRole("button", { name: /stop the batch/i }));

    expect(api.batches[0]?.signal?.aborted).toBe(true);
    expect(screen.getByText(/batch stopped/i)).toBeInTheDocument();
    expect(screen.getByText("Invoice 42")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /download json/i })).toBeDisabled();
    expect(screen.getByText(new RegExp(NO_EXPORT_HINT))).toBeInTheDocument();
  });

  it("keeps a running batch when the user cancels leaving through the logo", async () => {
    const { api, user } = await startBatch();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);

    await user.click(screen.getByRole("button", { name: /drive-to-text/i }));

    expect(confirm).toHaveBeenCalledWith(LEAVE_RUNNING_BATCH_MESSAGE);
    expect(api.batches[0]?.signal?.aborted).toBe(false);
    expect(statusRow(INVOICE.name).getByText("Pending")).toBeInTheDocument();
  });

  it("stops a running batch and goes home when the user confirms leaving", async () => {
    const { api, user } = await startBatch();
    vi.spyOn(window, "confirm").mockReturnValue(true);

    await user.click(screen.getByRole("button", { name: /drive-to-text/i }));

    expect(api.batches[0]?.signal?.aborted).toBe(true);
    expect(screen.getByLabelText("Folder link")).toBeInTheDocument();
  });

  it("goes home from finished results without asking", async () => {
    const { api, user } = await startBatch();
    await api.complete([done(INVOICE.id, "Invoice 42"), done(SCAN.id, "Scan")]);
    const confirm = vi.spyOn(window, "confirm");

    await user.click(screen.getByRole("button", { name: /drive-to-text/i }));

    expect(confirm).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Folder link")).toBeInTheDocument();
  });
});

describe("copying a file's text", () => {
  async function openResults() {
    const opened = await startBatch();
    const results = [done(INVOICE.id, "Invoice 42"), done(SCAN.id, "Scan")];
    await opened.api.complete(results);
    return opened;
  }

  it("copies the text and says so", async () => {
    const { user } = await openResults();
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

    await user.click(screen.getByRole("button", { name: /copy text/i }));

    expect(writeText).toHaveBeenCalledWith("Invoice 42");
    expect(screen.getByRole("button", { name: /copied/i })).toBeInTheDocument();
  });

  it("asks to select the text where the browser offers no clipboard", async () => {
    // Plain HTTP on another host than localhost, for example: navigator.clipboard is undefined.
    const { user } = await openResults();
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });

    await user.click(screen.getByRole("button", { name: /copy text/i }));

    expect(screen.getByText(COPY_REFUSED_MESSAGE)).toBeInTheDocument();
  });
});

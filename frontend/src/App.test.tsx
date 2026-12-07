/** The whole flow, through the page as a user sees it, with a fake API the test drives. */

import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { App } from "./App";
import { ApiError, type ApiClient } from "./api/client";
import type { BatchExport, DriveFile, FileResult, FolderListing, OcrLanguage } from "./api/types";
import { NO_FILE_MESSAGE, NO_LANGUAGE_MESSAGE } from "./components/FilesScreen";
import { batchExport, driveFile, listing } from "./test/fixtures";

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

  it("needs at least one OCR language", async () => {
    const { user } = await openFolder();

    for (const name of ["العربية", "Français", "English"])
      await user.click(screen.getByRole("button", { name }));

    expect(screen.getByRole("button", { name: /extract text/i })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(NO_LANGUAGE_MESSAGE);
  });
});

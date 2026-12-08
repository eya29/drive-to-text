/** Copies a file's text, and says whether it worked: some pages offer no clipboard. */

import { useEffect, useState } from "react";

import { CheckIcon, CopyIcon } from "./icons";

const COPY_FEEDBACK_MILLISECONDS = 2500;
export const COPY_REFUSED_MESSAGE = "Can't copy here: select the text instead";

type CopyState = "idle" | "copied" | "refused";

const COPY_LABELS: Record<CopyState, string> = {
  idle: "Copy text",
  copied: "Copied",
  refused: COPY_REFUSED_MESSAGE,
};

export function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<CopyState>("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => {
      setState("idle");
    }, COPY_FEEDBACK_MILLISECONDS);
    return () => {
      clearTimeout(timer);
    };
  }, [state]);

  async function copy() {
    // Browsers offer the clipboard only on HTTPS and localhost: elsewhere it is undefined.
    const clipboard = navigator.clipboard as Clipboard | undefined;
    try {
      if (clipboard === undefined) throw new Error("No clipboard on this page");
      await clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("refused");
    }
  }

  return (
    <button
      type="button"
      className="button button--small"
      onClick={() => {
        void copy();
      }}
    >
      {state === "copied" ? <CheckIcon size={16} /> : <CopyIcon size={16} />}
      <span aria-live="polite">{COPY_LABELS[state]}</span>
    </button>
  );
}

/** The bar at the top: the logo, which goes back to the start, and whether OCR is ready. */

import { OCR_LANGUAGES } from "../api/types";
import type { ReadinessState } from "../hooks/useReadiness";
import { Logo } from "./icons";

const READINESS_LABELS: Record<ReadinessState, string> = {
  checking: "Checking OCR…",
  ready: ["OCR ready", ...OCR_LANGUAGES].join(" · "),
  unavailable: "OCR unavailable",
  unknown: "Server not reachable",
};

const READINESS_HINTS: Partial<Record<ReadinessState, string>> = {
  unavailable: "Images and scanned pages can't be read. The server log says why.",
  unknown: "The server did not answer. Check that the API is running.",
};

interface HeaderProps {
  readiness: ReadinessState;
  onHome: () => void;
}

export function Header({ readiness, onHome }: HeaderProps) {
  return (
    <header className="header">
      <button type="button" className="brand" onClick={onHome}>
        <Logo />
        Drive-to-Text
      </button>
      <div className="header__end">
        <span
          className={`readiness readiness--${readiness}`}
          role="status"
          title={READINESS_HINTS[readiness]}
        >
          <span className="dot" />
          {READINESS_LABELS[readiness]}
        </span>
        <a className="header__link" href="/docs" target="_blank" rel="noreferrer">
          API docs
        </a>
      </div>
    </header>
  );
}

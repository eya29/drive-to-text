/** Loaded before every test: DOM matchers such as toBeInTheDocument, and a clean page. */

import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup();
});

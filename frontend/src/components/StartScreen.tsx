/** Step 1: paste a public folder link. */

import { useId, useState } from "react";

import { ArrowIcon, ErrorIcon, LinkIcon } from "./icons";

const STEPS = [
  {
    title: "Paste the link",
    text: "PDFs, PNGs and JPEGs are listed with their size. Everything else is counted and set aside.",
  },
  {
    title: "Choose the files",
    text: "Pick them one by one or select all, and choose the OCR languages.",
  },
  {
    title: "Watch it read",
    text: "Each file shows its status live. Read the text page by page, then download it all as JSON.",
  },
] as const;

interface StartScreenProps {
  initialUrl: string;
  loading: boolean;
  error: string | null;
  onSubmit: (url: string) => void;
}

export function StartScreen({ initialUrl, loading, error, onSubmit }: StartScreenProps) {
  const [url, setUrl] = useState(initialUrl);
  const inputId = useId();
  const errorId = useId();

  return (
    <main className="page">
      <section className="hero">
        <div className="hero__text">
          <span className="eyebrow">Step 1 of 3 · Folder</span>
          <h1 className="hero__title">
            Turn a Drive folder into text you can search, copy and export.
          </h1>
          <p className="hero__lead">
            Paste a public Google Drive folder link. Native PDFs are read directly; images and
            scanned pages go through OCR in Arabic, French and English.
          </p>
          <form
            className="folder-form"
            onSubmit={(event) => {
              event.preventDefault();
              onSubmit(url.trim());
            }}
          >
            <label className="folder-form__label" htmlFor={inputId}>
              Folder link
            </label>
            <div className="folder-form__row">
              <div className={error === null ? "field" : "field field--invalid"}>
                <LinkIcon size={20} />
                <input
                  id={inputId}
                  // Not type="url": the browser would refuse a link pasted without
                  // "https://", which the API accepts.
                  type="text"
                  inputMode="url"
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="https://drive.google.com/drive/folders/…"
                  value={url}
                  aria-invalid={error !== null}
                  aria-describedby={error === null ? undefined : errorId}
                  onChange={(event) => {
                    setUrl(event.target.value);
                  }}
                />
              </div>
              <button type="submit" className="button button--ink" disabled={loading}>
                {loading ? "Listing files…" : "List files"}
                <ArrowIcon />
              </button>
            </div>
            {error !== null && (
              <div className="alert" role="alert" id={errorId}>
                <ErrorIcon />
                <span>{error}</span>
              </div>
            )}
            <span className="hint">
              The folder must be shared as <strong>Anyone with the link</strong>. Nothing is stored
              after you leave.
            </span>
          </form>
        </div>
        <Illustration />
      </section>

      <ol className="steps">
        {STEPS.map((step, index) => (
          <li key={step.title} className="card step">
            <span className="step__number">{String(index + 1).padStart(2, "0")}</span>
            <strong className="step__title">{step.title}</strong>
            <span className="step__text">{step.text}</span>
          </li>
        ))}
      </ol>
    </main>
  );
}

/** A scanned page turning into text in the three languages. Decoration only. */
function Illustration() {
  return (
    <div className="illustration" aria-hidden="true">
      <div className="illustration__page">
        <div className="illustration__line" style={{ height: 12, width: "60%" }} />
        <div className="illustration__line" />
        <div className="illustration__line" style={{ width: "92%" }} />
        <div className="illustration__line" style={{ width: "96%" }} />
        <div className="illustration__line" style={{ height: 70, background: "#EEF0F4" }} />
        <div className="illustration__line" style={{ width: "88%" }} />
        <div className="illustration__line" style={{ width: "94%" }} />
        <div className="illustration__beam" />
      </div>
      <div className="illustration__text">
        <div style={{ display: "flex", gap: 8 }}>
          <span className="tag tag--ocr">OCR</span>
          <span className="tag tag--plain">page 1</span>
        </div>
        <p className="arabic" dir="rtl" lang="ar">
          إشعار للسكان: تنقطع المياه يوم الأحد من الساعة الثامنة صباحًا.
        </p>
        <p lang="fr">Avis aux résidents : coupure d’eau dimanche de 8 h à 12 h.</p>
        <p>Notice to residents: water off Sunday, 8 am to noon.</p>
      </div>
    </div>
  );
}

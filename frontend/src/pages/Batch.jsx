import { useRef, useState } from "react";
import { api } from "../api";
import { FLAG_LABELS, ModelPicker, useChoice, useModels } from "../models";

const CHUNK = 50; // texts per request (server max 100); smaller chunks keep each request short on a slow CPU
const MAX_ROWS = 1000;
const MAX_CHARS = 500;
const WARN_FLAGS = new Set(["unknown_words", "style_cue", "short"]);

/** Minimal RFC 4180 CSV parser: quoted fields, doubled quotes, commas/newlines inside quotes. */
export function parseCSV(text) {
  const rows = [];
  let row = [], field = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(field); field = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(field); rows.push(row); row = []; field = "";
    } else field += c;
  }
  if (field || row.length) { row.push(field); rows.push(row); }
  return rows.filter((r) => r.some((f) => f.trim()));
}

const csvCell = (v) => {
  const s = String(v ?? "");
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

function guessColumn(header) {
  const names = header.map((h) => h.trim().toLowerCase());
  const i = names.findIndex((h) => ["headline", "text", "title", "comment", "sentence"].includes(h));
  return i >= 0 ? i : 0;
}

export default function Batch() {
  const { models, error: modelsError } = useModels();
  const { model, update } = useChoice(models);
  const [input, setInput] = useState("");
  const [csv, setCsv] = useState(null); // {name, header, rows, col}
  const [results, setResults] = useState([]);
  const [progress, setProgress] = useState(null); // {done, total}
  const [error, setError] = useState("");
  const cancel = useRef(false);

  const texts = (() => {
    if (csv) return csv.rows.map((r) => (r[csv.col] ?? "").trim()).filter(Boolean);
    return input.split(/\r?\n/).map((t) => t.trim()).filter(Boolean);
  })();

  async function onFile(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 2_000_000) return setError("That file is over 2 MB. Split it into smaller files.");
    const body = await file.text();
    setError("");
    if (/\.txt$/i.test(file.name)) {
      setCsv(null);
      setInput(body);
      return;
    }
    const rows = parseCSV(body);
    if (!rows.length) return setError("The file is empty.");
    const header = rows[0];
    const hasHeader = header.length > 1 || /^(headline|text|title|comment|sentence)$/i.test(header[0].trim());
    setCsv({
      name: file.name,
      header: hasHeader ? header : header.map((_, i) => `column ${i + 1}`),
      rows: hasHeader ? rows.slice(1) : rows,
      col: hasHeader ? guessColumn(header) : 0,
    });
  }

  async function run() {
    const list = texts.slice(0, MAX_ROWS);
    setError("");
    setResults([]);
    cancel.current = false;
    setProgress({ done: 0, total: list.length });
    const out = [];
    try {
      for (let i = 0; i < list.length; i += CHUNK) {
        if (cancel.current) break;
        const chunk = list.slice(i, i + CHUNK);
        // Over-long rows are reported locally instead of failing the whole request.
        const ok = chunk.filter((t) => t.length <= MAX_CHARS);
        const res = ok.length ? (await api.batch(ok, model.key)).results : [];
        let k = 0;
        for (const t of chunk) {
          out.push(t.length <= MAX_CHARS ? res[k++] : { text: t, error: `Longer than ${MAX_CHARS} characters`, flags: [], top_words: [] });
        }
        setResults([...out]);
        setProgress({ done: out.length, total: list.length });
      }
    } catch (err) {
      setError(`${err.message} ${out.length ? `Stopped after ${out.length} rows; the results so far are kept.` : ""}`);
    } finally {
      setProgress(null);
    }
  }

  function download() {
    const head = ["text", "label", "probability_sarcastic", "confidence", "top_words", "flags", "error"];
    const lines = [head.join(",")].concat(
      results.map((r) =>
        [r.text, r.label, r.probability?.toFixed(4), r.confidence?.toFixed(4), r.top_words.join(" "), r.flags.join(" "), r.error]
          .map(csvCell)
          .join(",")
      )
    );
    const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `sarcasense-${model.key}-results.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  const scored = results.filter((r) => r.label);
  const nSarc = scored.filter((r) => r.is_sarcastic).length;
  const nFlag = scored.filter((r) => r.flags.some((f) => WARN_FLAGS.has(f))).length;

  return (
    <>
      <section className="intro">
        <div className="label" style={{ marginBottom: 10 }}>The wire desk</div>
        <h1>Check many at once</h1>
        <p>
          Paste one headline per line, or upload a CSV or text file (up to {MAX_ROWS} rows). Nothing here is saved to your
          history. You can download the results as a CSV.
        </p>
      </section>

      <div className="desk batch-input">
        {csv ? (
          <div>
            <p style={{ margin: 0 }}>
              <b>{csv.name}</b> · {csv.rows.length} rows{" "}
              <button className="linkbtn" onClick={() => setCsv(null)}>Remove file</button>
            </p>
            {csv.header.length > 1 && (
              <div className="row">
                <label className="label" htmlFor="col">Column with the text</label>
                <select id="col" value={csv.col} onChange={(e) => setCsv({ ...csv, col: Number(e.target.value) })}>
                  {csv.header.map((h, i) => (
                    <option key={i} value={i}>{h || `column ${i + 1}`}</option>
                  ))}
                </select>
              </div>
            )}
          </div>
        ) : (
          <>
            <label htmlFor="batch" className="sr-only">Headlines, one per line</label>
            <textarea
              id="batch"
              value={input}
              placeholder={"Area man completes entire workout in his head\nCity council approves new budget"}
              onChange={(e) => setInput(e.target.value)}
            />
          </>
        )}
        <div className="row">
          <input type="file" accept=".csv,.txt,text/csv,text/plain" onChange={onFile} aria-label="Upload a CSV or text file" />
          <span className="label">
            {texts.length} {texts.length === 1 ? "text" : "texts"}
            {texts.length > MAX_ROWS && ` · only the first ${MAX_ROWS} will be analysed`}
          </span>
        </div>
        <ModelPicker models={models} model={model} onChange={update} showMethod={false} />
        <div className="desk-foot">
          <span className="label">Top words come from occlusion (leave one word out)</span>
          {progress ? (
            <button className="btn ghost" type="button" onClick={() => (cancel.current = true)}>Stop</button>
          ) : (
            <button className="btn" type="button" disabled={!texts.length || !model} onClick={run}>Analyze all</button>
          )}
        </div>
        {progress && (
          <>
            <div className="progress" aria-hidden="true"><i style={{ width: `${(progress.done / progress.total) * 100}%` }} /></div>
            <p className="label" role="status">Analysed {progress.done} / {progress.total}</p>
          </>
        )}
      </div>

      {(error || modelsError) && <p className="error" role="alert">{error || modelsError}</p>}

      {results.length > 0 && (
        <>
          <div className="tally" style={{ marginTop: 30, borderTop: "1px solid var(--rule)" }}>
            <div><b>{nSarc}</b><span className="label">sarcastic</span></div>
            <div><b>{scored.length - nSarc}</b><span className="label">not sarcastic</span></div>
            <div><b>{nFlag}</b><span className="label">worth a second look</span></div>
          </div>
          <div className="batch-head">
            <span className="label">{results.length} rows · {model?.name}</span>
            <button className="btn small" onClick={download} disabled={!!progress}>Download CSV</button>
          </div>
          <div className="batch-table-wrap">
            <table className="batch-table">
              <thead>
                <tr>
                  <th className="label">#</th>
                  <th className="label">Text</th>
                  <th className="label">Verdict</th>
                  <th className="label" style={{ textAlign: "right" }}>Conf.</th>
                  <th className="label">Leaned on</th>
                  <th className="label">Checks</th>
                </tr>
              </thead>
              <tbody>
                {results.map((r, i) => (
                  <tr key={i}>
                    <td className="num">{i + 1}</td>
                    <td className="text">{r.text}</td>
                    <td>
                      {r.label ? (
                        <span className={`verdict-tag ${r.is_sarcastic ? "s" : "n"}`}>{r.label}</span>
                      ) : (
                        <span className="flag warn">{r.error}</span>
                      )}
                    </td>
                    <td className="num">{r.confidence != null ? `${Math.round(r.confidence * 100)}%` : ""}</td>
                    <td>{r.top_words.join(", ")}</td>
                    <td>
                      {r.flags.map((f) => (
                        <span key={f} className={`flag${WARN_FLAGS.has(f) ? " warn" : ""}`}>{FLAG_LABELS[f] || f}</span>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}

import { useEffect, useMemo, useState } from "react";

const STRONG = 0.6; // |score| above which a word is treated as a heavy hitter
const WORD_STEP_MS = 45; // keep in sync with --n * 45ms in styles.css

const METHOD_NAMES = {
  integrated_gradients: "Integrated Gradients",
  occlusion: "occlusion",
  grad_x_input: "gradient × input",
  attention: "attention weights",
};

function useCountUp(target, delay, duration = 1000) {
  const [value, setValue] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setValue(target);
      return;
    }
    let raf;
    const timer = setTimeout(() => {
      let start;
      const tick = (now) => {
        start ??= now;
        const p = Math.min(1, (now - start) / duration);
        setValue(Math.round(target * (1 - Math.pow(1 - p, 3))));
        if (p < 1) raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);
    }, delay);
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(raf);
    };
  }, [target, delay, duration]);
  return value;
}

const pct = (x) => `${Math.round(x * 100)}%`;
const signedPct = (x) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.round(Math.abs(x) * 100)}`;

export default function ResultCard({ result }) {
  const sarcastic = result.is_sarcastic;
  const signed = result.signed;
  const n = result.tokens.length;
  const direction = sarcastic ? 1 : -1;

  // Settle the needle on the next frame so the CSS transition runs from the centre.
  const [settled, setSettled] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setSettled(true));
    return () => cancelAnimationFrame(id);
  }, []);

  const shown = useCountUp(Math.round(result.confidence * 100), n * WORD_STEP_MS + 1250);

  // Footnote ranks (1-3) for the words that pushed hardest towards the verdict, and the top influences.
  const { ranks, top } = useMemo(() => {
    const toward = (t) => (signed ? t.score * direction : t.score);
    const order = result.tokens.map((t, i) => ({ ...t, i })).sort((a, b) => toward(b) - toward(a));
    const ranks = new Map();
    order
      .filter((t) => toward(t) >= 0.5)
      .slice(0, 3)
      .forEach((t, r) => ranks.set(t.i, r + 1));
    const seen = new Set();
    const top = [];
    for (const t of [...order].sort((a, b) => Math.abs(b.score) - Math.abs(a.score))) {
      if (seen.has(t.word) || !/[\p{L}\p{N}]/u.test(t.word)) continue;
      seen.add(t.word);
      top.push(t);
      if (top.length === 5) break;
    }
    return { ranks, top };
  }, [result, signed, direction]);

  const tokenClass = (t) => {
    const c = ["token"];
    if (Math.abs(t.score) >= STRONG && (!signed || t.score * direction > 0)) c.push("strong");
    if (signed) c.push(t.score >= 0 ? "pos" : "neg");
    if (t.unknown) c.push("unk");
    return c.join(" ");
  };
  const tip = (t) =>
    (signed
      ? `${signedPct(t.score)} → ${t.score >= 0 ? "sarcastic" : "not sarcastic"}`
      : `attention ${pct(t.score)}`) + (t.unknown ? " · unknown word" : "");

  const warns = result.warnings.filter((w) => w.level === "warn");
  const infos = result.warnings.filter((w) => w.level !== "warn");

  return (
    <article
      className={`dispatch ${sarcastic ? "is-sarcastic" : "is-sincere"}${signed ? " is-signed" : ""}`}
      style={{ "--n": n }}
      aria-live="polite"
    >
      <div className="dispatch-head">
        <div>
          <div className="label" style={{ marginBottom: 12 }}>The verdict</div>
          <div className="stamp">{result.label}</div>
        </div>
        <div className="confidence">
          <div className="label">Confidence</div>
          <div className="num">
            {shown}
            <sup>%</sup>
          </div>
        </div>
      </div>
      <p className="label byline">
        {result.model_name} · explained with {METHOD_NAMES[result.method] || result.method}
      </p>

      <p className="tokens" aria-label={result.cleaned_text}>
        {result.tokens.map((t, i) => (
          <span
            key={i}
            className={tokenClass(t)}
            style={{ "--i": i, "--a": Math.abs(t.score) }}
            data-tip={tip(t)}
          >
            {t.word}
            {ranks.has(i) && <sup>{ranks.get(i)}</sup>}
          </span>
        ))}
      </p>
      <p className="label caption">
        {signed ? (
          <>
            <span className="key pos" /> pushed towards sarcastic &nbsp; <span className="key neg" /> pushed towards not
            sarcastic · stronger colour = bigger effect
          </>
        ) : (
          "Marker strength = how much weight the model gave each word"
        )}
        {result.tokens.some((t) => t.unknown) && " · dotted underline = word the model has never seen"}
      </p>

      <div className="gauge">
        <div className="gauge-scale">
          <div className="gauge-needle" style={{ left: `${(settled ? result.probability : 0.5) * 100}%` }} />
        </div>
        <div className="gauge-ends label">
          <span>Not sarcastic</span>
          <span>Sarcastic</span>
        </div>
      </div>

      <ol className="influence">
        {top.map((t, r) => (
          <li
            key={t.word}
            className={signed ? (t.score >= 0 ? "pos" : "neg") : ""}
            style={{ "--r": r, "--a": Math.abs(t.score) }}
          >
            <span className="rank">{String(r + 1).padStart(2, "0")}</span>
            <span className="word">{t.word}</span>
            <span className="bar"><i /></span>
            <span className="pct">{signed ? signedPct(t.score) : pct(t.score)}</span>
          </li>
        ))}
      </ol>

      {(warns.length > 0 || infos.length > 0) && (
        <section className="reading-notes">
          <div className="label">Reading notes</div>
          {warns.map((w) => (
            <p key={w.code} className="notice warn">{w.message}</p>
          ))}
          {infos.map((w) => (
            <p key={w.code} className="notice">{w.message}</p>
          ))}
        </section>
      )}

      <p className="muted small fineprint">
        {result.model === "v1"
          ? "Shown as v1 reads it: lowercased, contractions expanded, words reduced to their root."
          : "Shown as the model reads it: lowercased and split into words and punctuation."}{" "}
        {signed
          ? "Scores are relative to the strongest word. They describe how this model decided, not whether the text really is sarcastic."
          : "Attention shows what the model weighted, not proof of why it decided."}
        {result.model !== "v1" && Math.abs(result.raw_probability - result.probability) >= 0.005 && (
          <> Confidence is calibrated; before calibration the model said {pct(result.raw_probability)} sarcastic.</>
        )}
      </p>
    </article>
  );
}

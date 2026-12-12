import { useEffect, useState } from "react";
import { api } from "./api";

// Plain-language notes for each explanation method (shown under the picker).
export const METHOD_NOTES = {
  integrated_gradients: "Shows which way each word pushed the verdict, and how hard.",
  occlusion: "Takes each word out in turn and measures how far the score moves.",
  grad_x_input: "A quicker, rougher version of the same push-and-pull scores.",
  attention: "Shows where the attention layer looked. It can't tell you which way a word pushed.",
};

export const FLAG_LABELS = {
  short: "very short",
  truncated: "cut to max length",
  unknown_words: "many unknown words",
  borderline: "borderline",
  style_cue: "TheOnion-style words",
};

let cache = null;

/** The models the server offers (fetched once per page load). */
export function useModels() {
  const [models, setModels] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    cache ??= api.models().catch((e) => {
      cache = null;
      throw e;
    });
    let live = true;
    cache.then((m) => live && setModels(m)).catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, []);
  return { models, error };
}

const KEY = "sarcasense.choice";

/** The user's chosen model + method, remembered in this browser, always valid for the loaded models. */
export function useChoice(models) {
  const [choice, setChoice] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(KEY)) || {};
    } catch {
      return {};
    }
  });
  const model = models?.find((m) => m.key === choice.model) || models?.find((m) => m.default) || models?.[0];
  const method = model?.methods.some((x) => x.key === choice.method) ? choice.method : model?.default_method;

  function update(next) {
    const m = next.model ? models.find((x) => x.key === next.model) : model;
    let meth = next.method ?? method;
    // Switching model keeps the method if the new model supports it.
    if (!m.methods.some((x) => x.key === meth)) meth = m.default_method;
    const merged = { model: m.key, method: meth };
    setChoice(merged);
    try {
      localStorage.setItem(KEY, JSON.stringify(merged));
    } catch {
      /* private mode: just don't remember */
    }
  }
  return { model, method, update };
}

export function ModelPicker({ models, model, method, onChange, showMethod = true }) {
  if (!models) return null;
  const pct = (x) => (x == null ? "" : `${(x * 100).toFixed(1)}%`);
  return (
    <div className="controls">
      <label title={model.description}>
        <span className="label">Model</span>
        <select value={model.key} onChange={(e) => onChange({ model: e.target.value })}>
          {models.map((m) => (
            <option key={m.key} value={m.key}>
              {m.name}
              {m.test_accuracy != null ? ` · ${pct(m.test_accuracy)} accurate` : ""}
            </option>
          ))}
        </select>
      </label>
      {showMethod && (
        <label>
          <span className="label">Explain with</span>
          <select value={method} onChange={(e) => onChange({ method: e.target.value })}>
            {model.methods.map((m) => (
              <option key={m.key} value={m.key}>{m.label}</option>
            ))}
          </select>
        </label>
      )}
      {showMethod && METHOD_NOTES[method] && <p className="muted small controls-note">{METHOD_NOTES[method]}</p>}
    </div>
  );
}

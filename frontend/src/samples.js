// The five example headlines shown under the text box. They are fixed (the same for every visitor).
// Written for this demo, none copied from the training data. Scores with the default model (v2, calibrated):
// the three satirical ones 0.97-1.00 sarcastic; "Lawmakers reach deal..." 0.15 and "Governors call for federal
// help..." 0.42 (not sarcastic, but flagged as borderline). They are NOT a benchmark: the model is noticeably
// less reliable on plain wire-style news than on these (see "Known limitations" in docs/ml/MODEL.md).
export const SAMPLES = [
  "Nation's coworkers agree meeting could have been an email",
  "Lawmakers reach deal to avoid government shutdown",
  "Man who said he would be right back leaves party for fourth consecutive hour",
  "Governors call for federal help after hurricane damage",
  "Area man bravely announces he is going to bed early tonight",
];

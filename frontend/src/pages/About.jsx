import { Link } from "react-router-dom";

export default function About() {
  return (
    <article className="about">
      <section className="intro">
        <div className="label kicker">From the editor</div>
        <h1>About SarcaSense</h1>
        <p>
          SarcaSense is a free sarcasm detector for news headlines. Give it a headline or a short sentence and it tells
          you whether it reads as sarcastic, how sure it is, and which words pushed it either way.
        </p>
      </section>

      <h2>How it works</h2>
      <p>
        The default model, SarcaSense-RNN v2, is a small neural network. It turns each word into a GloVe word vector,
        reads the sentence in both directions with an LSTM layer and a GRU layer, and averages what it found into one
        score. To explain a verdict, it measures how much each word moved that score. Those are the coloured words you
        see in the result.
      </p>

      <h2>What it learned from</h2>
      <p>
        About 28,000 headlines from the{" "}
        <a
          href="https://www.kaggle.com/datasets/rmisra/news-headlines-dataset-for-sarcasm-detection"
          target="_blank"
          rel="noopener noreferrer"
        >
          News Headlines Dataset for Sarcasm Detection
        </a>
        . The sarcastic ones come from TheOnion and the serious ones from HuffPost.
      </p>

      <h2>How accurate it is</h2>
      <p>
        It gets about 88% of headlines right when tested on ones it has not seen. The first version, which you can still
        pick on the <Link to="/">Analyze</Link> page, scored 86.5%.
      </p>

      <h2>Where it goes wrong</h2>
      <ul>
        <li>It was trained on headlines, so sarcasm in everyday conversation often slips past it.</li>
        <li>It has partly learned TheOnion's style. Words like "area man" can tip a verdict on their own.</li>
        <li>Very short texts, and texts full of words it has never met, are close to guesswork.</li>
      </ul>
      <p>When one of these applies, the result usually comes with a note telling you so.</p>

      <h2>Checking a whole list</h2>
      <p>
        The <Link to="/batch">Batch</Link> page takes up to 1,000 headlines, pasted or from a CSV file, and gives you the
        results as a CSV.
      </p>

      <h2>Source code</h2>
      <p>
        SarcaSense is on{" "}
        <a href="https://github.com/razanaqvi14/SarcaSense" target="_blank" rel="noopener noreferrer">GitHub</a>,
        including the training notebooks and a technical report comparing it with larger models.
      </p>
    </article>
  );
}

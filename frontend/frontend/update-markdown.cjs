const fs = require('fs');
const file = 'src/App.tsx';

let code = fs.readFileSync(file, 'utf8');

if (!code.includes("react-markdown")) {
  const importMatch = code.match(/^import .*?;?\r?\n/m);

  if (!importMatch) {
    throw new Error("Could not locate the import section.");
  }

  code = code.replace(
    importMatch[0],
    importMatch[0] +
      "import ReactMarkdown from 'react-markdown'\n" +
      "import remarkGfm from 'remark-gfm'\n"
  );
}

const oldAnswer = '<div className="answer-text">{answer}</div>';
const newAnswer =
  '<div className="answer-text"><ReactMarkdown remarkPlugins={[remarkGfm]}>{answer}</ReactMarkdown></div>';

if (code.includes(oldAnswer)) {
  code = code.replace(oldAnswer, newAnswer);
} else if (!code.includes('<ReactMarkdown')) {
  throw new Error(
    "Could not safely locate the answer display. No changes were written. Share the answer-rendering section of App.tsx."
  );
}

fs.writeFileSync(file, code, 'utf8');
console.log('Markdown integration completed.');

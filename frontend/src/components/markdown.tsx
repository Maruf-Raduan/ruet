import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { langOf } from "@/lib/format";

/** The page already has a title and section headings, so headings in the text stay small. */
const heading: Components["h1"] = ({ children }) => <h4 className="mt-5 font-semibold first:mt-0">{children}</h4>;

const components: Components = {
  h1: heading,
  h2: heading,
  h3: heading,
  h4: heading,
  ul: ({ children }) => <ul className="list-disc space-y-1 pl-5">{children}</ul>,
  ol: ({ children, start }) => (
    <ol start={start} className="list-decimal space-y-1 pl-5">
      {children}
    </ol>
  ),
  table: ({ children }) => (
    <div className="overflow-x-auto">
      <table className="border-y">{children}</table>
    </div>
  ),
  tr: ({ children }) => <tr className="border-b last:border-0">{children}</tr>,
  th: ({ children }) => <th className="py-1.5 pr-6 text-left align-bottom font-semibold">{children}</th>,
  td: ({ children }) => <td className="py-1.5 pr-6 align-top">{children}</td>,
  // Outside text must not lead an officer to another site or load anything from one.
  a: ({ children }) => <>{children}</>,
  img: () => null,
};

/** Shows text from outside. HTML in it stays plain text. */
export function Markdown({ text }: { text: string }) {
  return (
    <div lang={langOf(text)} className="max-w-[75ch] space-y-3 not-lang-bn:leading-relaxed">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import "./rich-text.css";

const marker = "<!--hrms-rich-text-->";
const allowed = new Set(["P", "DIV", "H2", "H3", "STRONG", "B", "EM", "I", "U", "UL", "OL", "LI", "BR"]);
const blocked = new Set(["SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "SVG", "MATH", "TEMPLATE"]);

// Rebuild formatting without attributes, links, images or executable markup.
function cleanHtml(value: string): string {
  const source = new DOMParser().parseFromString(value, "text/html");
  const target = document.createElement("div");
  function copy(node: Node, parent: Node) {
    if (node.nodeType === Node.TEXT_NODE) {parent.appendChild(document.createTextNode(node.textContent || "")); return;}
    if (!(node instanceof Element) || blocked.has(node.tagName)) return;
    const next = allowed.has(node.tagName) ? document.createElement(node.tagName.toLowerCase()) : parent;
    if (next !== parent) parent.appendChild(next);
    node.childNodes.forEach(child => copy(child, next));
  }
  source.body.childNodes.forEach(node => copy(node, target));
  return target.innerHTML;
}

function initialHtml(value: string) {
  if (value.startsWith(marker)) return cleanHtml(value.slice(marker.length));
  const node = document.createElement("div"); node.textContent = value;
  return node.innerHTML.replace(/\r?\n/g, "<br>");
}

export function richTextPlain(value: string): string {
  return value.startsWith(marker) ? new DOMParser().parseFromString(cleanHtml(value.slice(marker.length)), "text/html").body.textContent || "" : value;
}

export function RichText({value}: {value: string}) {
  return value.startsWith(marker) ? <div className="rich-text-content" dangerouslySetInnerHTML={{__html: cleanHtml(value.slice(marker.length))}} /> : <p style={{whiteSpace: "pre-wrap"}}>{value}</p>;
}

export function RichTextEditor({name, label, value, required}: {name: string; label: string; value: string; required?: boolean}) {
  const editor = useRef<HTMLDivElement>(null);
  const selection = useRef<Range | null>(null);
  const [stored, setStored] = useState(value);
  const [error, setError] = useState("");
  useEffect(() => {if (editor.current) editor.current.innerHTML = initialHtml(value);}, [value]);
  function remember() {
    const current = window.getSelection();
    if (current?.rangeCount && editor.current?.contains(current.anchorNode)) selection.current = current.getRangeAt(0).cloneRange();
  }
  function sync() {
    if (!editor.current) return;
    const html = cleanHtml(editor.current.innerHTML);
    const next = marker + html;
    if (next.length > 20000) {setError("The description is too long. Please shorten it before saving.");}
    else setError("");
    setStored(richTextPlain(next).trim() ? next : ""); remember();
  }
  function command(action: string, argument?: string) {
    editor.current?.focus();
    if (selection.current && editor.current?.contains(selection.current.commonAncestorContainer)) {
      const current = window.getSelection(); current?.removeAllRanges(); current?.addRange(selection.current);
    }
    document.execCommand(action, false, argument); sync();
  }
  return <span className="rich-text-editor">
    <span className="rich-text-toolbar" role="group" aria-label={`${label} formatting`}>
      {[["Paragraph", "formatBlock", "p"], ["Heading", "formatBlock", "h2"], ["Subheading", "formatBlock", "h3"], ["Bold", "bold"], ["Italic", "italic"], ["Underline", "underline"], ["• Bullet list", "insertUnorderedList"], ["1. Numbered list", "insertOrderedList"], ["Clear formatting", "removeFormat"]].map(([title, action, argument]) => <button key={title} type="button" onMouseDown={event => event.preventDefault()} onClick={() => command(action, argument)} title={title}>{title}</button>)}
    </span>
    <div ref={editor} className="rich-text-content rich-text-editable" contentEditable suppressContentEditableWarning role="textbox" aria-label={label} aria-multiline="true" aria-required={required} onInput={sync} onKeyUp={remember} onMouseUp={remember} onBlur={remember}
      onPaste={event => {event.preventDefault(); const text = event.clipboardData.getData("text/plain"); document.execCommand("insertText", false, text); sync();}} />
    <input type="hidden" name={name} value={stored} />
    {error && <small className="error" role="alert">{error}</small>}
    <small className="muted">Select text to format it, or choose a list style before typing.</small>
  </span>;
}

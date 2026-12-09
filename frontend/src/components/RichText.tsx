import { useEffect, useRef, useState } from "react";
import "./rich-text.css";

const marker = "<!--hrms-rich-text-->";
const allowed = new Set(["P", "DIV", "SPAN", "FONT", "H1", "H2", "H3", "H4", "H5", "H6", "A", "S", "STRIKE", "SUB", "SUP", "BLOCKQUOTE", "PRE", "CODE", "HR", "TABLE", "THEAD", "TBODY", "TFOOT", "TR", "TH", "TD", "STRONG", "B", "EM", "I", "U", "UL", "OL", "LI", "BR"]);
const blocked = new Set(["SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "SVG", "MATH", "TEMPLATE"]);

const fonts = ["Arial", "Calibri", "Georgia", "Times New Roman", "Verdana", "Tahoma", "Courier New"];
function safeLink(value: string): string | null {
  try {const url = new URL(value); return ["http:", "https:", "mailto:", "tel:"].includes(url.protocol) ? url.href : null;} catch {return null;}
}
function sizePx(value: string): string {
  const match = /^(\d+(?:\.\d+)?)(px|pt|em|rem|%)$/.exec(value);
  if (!match) return "";
  const amount = Number(match[1]) * ({px: 1, pt: 4 / 3, em: 16, rem: 16, "%": .16}[match[2]] || 1);
  return `${Math.min(72, Math.max(8, amount))}px`;
}
// Rebuild only supported formatting. Event handlers, executable URLs and
// arbitrary styles/attributes never reach saved content or the public page.
export function cleanHtml(value: string): string {
  const source = new DOMParser().parseFromString(value, "text/html");
  const target = document.createElement("div");
  function copy(node: Node, parent: Node) {
    if (node.nodeType === Node.TEXT_NODE) {parent.appendChild(document.createTextNode(node.textContent || "")); return;}
    if (!(node instanceof Element) || blocked.has(node.tagName)) return;
    const next = allowed.has(node.tagName) ? document.createElement(node.tagName === "FONT" ? "span" : node.tagName.toLowerCase()) : parent;
    if (next !== parent) parent.appendChild(next);
    if (next instanceof HTMLElement && next !== parent && node instanceof HTMLElement) {
      if (node.tagName === "A") {
        const href = safeLink(node.getAttribute("href") || "");
        if (href) {next.setAttribute("href", href); next.setAttribute("target", "_blank"); next.setAttribute("rel", "noopener noreferrer");}
      }
      const style = node.style;
      for (const [property, raw] of [["color", style.color || node.getAttribute("color") || ""], ["backgroundColor", style.backgroundColor]] as const) {
        if (raw && !/url|var\(|expression|[;{}]/i.test(raw)) next.style[property] = raw;
      }
      const family = (style.fontFamily || node.getAttribute("face") || "").split(",")[0].replace(/["']/g, "").trim();
      const font = fonts.find(item => item.toLowerCase() === family.toLowerCase());
      if (font) next.style.fontFamily = font;
      const legacySizes = ["10px", "13px", "16px", "18px", "24px", "32px", "48px"];
      const size = sizePx(style.fontSize) || (node.tagName === "FONT" ? legacySizes[Number(node.getAttribute("size")) - 1] : "");
      if (size) next.style.fontSize = size;
      const align = style.textAlign || node.getAttribute("align") || "";
      if (["left", "center", "right", "justify"].includes(align)) next.style.textAlign = align;
      if (/^\d+(\.\d+)?$/.test(style.lineHeight)) next.style.lineHeight = String(Math.min(3, Math.max(1, Number(style.lineHeight))));
      for (const property of ["marginLeft", "paddingLeft"] as const) {
        const size = sizePx(style[property]);
        if (size) next.style[property] = size;
      }
      if (["disc", "circle", "square", "decimal", "lower-alpha", "upper-alpha", "lower-roman", "upper-roman"].includes(style.listStyleType)) next.style.listStyleType = style.listStyleType;
      if (node.tagName === "OL" && /^\d{1,4}$/.test(node.getAttribute("start") || "")) next.setAttribute("start", node.getAttribute("start")!);
      if (["TD", "TH"].includes(node.tagName)) for (const attr of ["colspan", "rowspan"]) {
        const count = Number(node.getAttribute(attr)); if (Number.isInteger(count) && count > 1 && count <= 20) next.setAttribute(attr, String(count));
      }
    }
    let content = next;
    // Word and Google Docs often put inline formatting on spans instead of
    // semantic tags. Keep those meanings without copying arbitrary styles.
    if (node instanceof HTMLElement) {
      const weight = node.style.fontWeight;
      const tags = [
        weight === "bold" || Number(weight) >= 600 ? "strong" : "",
        node.style.fontStyle === "italic" ? "em" : "",
        (node.style.textDecorationLine || node.style.textDecoration).includes("line-through") ? "s" : "",
        (node.style.textDecorationLine || node.style.textDecoration).includes("underline") ? "u" : "",
      ];
      for (const tag of tags) if (tag) {
        const wrapper = document.createElement(tag); content.appendChild(wrapper); content = wrapper;
      }
    }
    node.childNodes.forEach(child => copy(child, content));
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
  const [linkOpen, setLinkOpen] = useState(false);
  const [url, setUrl] = useState("");
  const [tableOpen, setTableOpen] = useState(false);
  const [tableRows, setTableRows] = useState(3);
  const [tableColumns, setTableColumns] = useState(2);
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
  function restore() {
    editor.current?.focus();
    if (selection.current && editor.current?.contains(selection.current.commonAncestorContainer)) {
      const current = window.getSelection(); current?.removeAllRanges(); current?.addRange(selection.current);
    }
  }
  function command(action: string, argument?: string) {
    restore();
    document.execCommand(action, false, argument); sync();
  }
  return <span className="rich-text-editor">
    <span className="rich-text-toolbar" role="group" aria-label={`${label} formatting`}>
      <select aria-label="Paragraph style" defaultValue="" onChange={event => {command("formatBlock", event.target.value); event.target.value = "";}}><option value="" disabled>Paragraph style</option>{[["p", "Paragraph"], ["h1", "Heading 1"], ["h2", "Heading 2"], ["h3", "Heading 3"], ["h4", "Heading 4"], ["h5", "Heading 5"], ["h6", "Heading 6"], ["blockquote", "Quote"], ["pre", "Code block"]].map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select>
      <select aria-label="Font" defaultValue="" onChange={event => {command("fontName", event.target.value); event.target.value = "";}}><option value="" disabled>Font</option>{fonts.map(font => <option key={font}>{font}</option>)}</select>
      <select aria-label="Font size" defaultValue="" onChange={event => {command("fontSize", event.target.value); event.target.value = "";}}><option value="" disabled>Size</option>{["10", "13", "16", "18", "24", "32", "48"].map((size, index) => <option key={size} value={index + 1}>{size}px</option>)}</select>
      {[["Bold", "bold"], ["Italic", "italic"], ["Underline", "underline"], ["Strikethrough", "strikeThrough"], ["Subscript", "subscript"], ["Superscript", "superscript"], ["Bullet list", "insertUnorderedList"], ["Numbered list", "insertOrderedList"], ["Indent", "indent"], ["Outdent", "outdent"], ["Align left", "justifyLeft"], ["Centre", "justifyCenter"], ["Align right", "justifyRight"], ["Justify", "justifyFull"], ["Horizontal line", "insertHorizontalRule"], ["Remove link", "unlink"], ["Clear formatting", "removeFormat"], ["Undo", "undo"], ["Redo", "redo"]].map(([title, action]) => <button key={title} type="button" onMouseDown={event => event.preventDefault()} onClick={() => command(action)} title={title}>{title}</button>)}
      <label className="rich-text-colour">Text colour<input type="color" defaultValue="#1e293b" aria-label="Text colour" onChange={event => command("foreColor", event.target.value)} /></label>
      <label className="rich-text-colour">Highlight<input type="color" defaultValue="#fef08a" aria-label="Highlight colour" onChange={event => command("hiliteColor", event.target.value)} /></label>
      <button type="button" onMouseDown={event => event.preventDefault()} onClick={() => setLinkOpen(current => !current)}>Insert link</button>
      <button type="button" onMouseDown={event => event.preventDefault()} onClick={() => setTableOpen(current => !current)}>Insert table</button>
    </span>
    {linkOpen && <span className="rich-text-toolbar"><input type="url" aria-label="Link address" placeholder="https://example.com" value={url} onChange={event => setUrl(event.target.value)} /><button type="button" onClick={() => {const href = safeLink(url.trim()); if (!href) {setError("Enter an http, https, email or telephone link."); return;} command("createLink", href); setLinkOpen(false); setUrl(""); setError("");}}>Apply link to selected text</button><button type="button" onClick={() => setLinkOpen(false)}>Cancel</button></span>}
    {tableOpen && <span className="rich-text-toolbar"><label>Rows<input type="number" min={1} max={10} value={tableRows} onChange={event => setTableRows(Number(event.target.value))} /></label><label>Columns<input type="number" min={1} max={10} value={tableColumns} onChange={event => setTableColumns(Number(event.target.value))} /></label><button type="button" onClick={() => {if (![tableRows, tableColumns].every(number => Number.isInteger(number) && number >= 1 && number <= 10)) {setError("Choose 1 to 10 rows and columns."); return;} command("insertHTML", `<table><tbody>${Array.from({length: tableRows}, () => `<tr>${"<td><br></td>".repeat(tableColumns)}</tr>`).join("")}</tbody></table><p><br></p>`); setTableOpen(false);}}>Insert table</button><button type="button" onClick={() => setTableOpen(false)}>Cancel</button></span>}
    <div ref={editor} className="rich-text-content rich-text-editable" contentEditable suppressContentEditableWarning role="textbox" aria-label={label} aria-multiline="true" aria-required={required} onInput={sync} onKeyUp={remember} onMouseUp={remember} onBlur={remember}
      onPaste={event => {
        event.preventDefault();
        const html = event.clipboardData.getData("text/html");
        if (html) document.execCommand("insertHTML", false, cleanHtml(html));
        else document.execCommand("insertText", false, event.clipboardData.getData("text/plain"));
        sync();
      }} />
    <input type="hidden" name={name} value={stored} />
    {error && <small className="error" role="alert">{error}</small>}
    <small className="muted">Paste formatted text from Word, Google Docs or a web page. Common formatting, links, colours, lists and tables are kept. Select text to adjust its formatting.</small>
  </span>;
}

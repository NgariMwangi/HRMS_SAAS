"""Private DOCX text previews, without external document services."""
from io import BytesIO
from zipfile import ZipFile, BadZipFile
from xml.etree import ElementTree
from html import escape

from fastapi import HTTPException
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer


def docx_preview(content: bytes) -> bytes:
    try:
        with ZipFile(BytesIO(content)) as archive:
            info = archive.getinfo('word/document.xml')
            if info.file_size > 5 * 1024 * 1024:
                raise ValueError('Document too large to preview')
            root = ElementTree.fromstring(archive.read(info))
        namespace = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        paragraphs = []
        for paragraph in root.findall('.//w:p', namespace):
            parts = []
            for node in paragraph.iter():
                tag = node.tag.rsplit('}', 1)[-1]
                if tag == 't': parts.append(node.text or '')
                elif tag == 'tab': parts.append('    ')
                elif tag in {'br', 'cr'}: parts.append('\n')
            text = ''.join(parts).strip()
            if text:
                paragraphs.append(text)
        if not paragraphs:
            raise ValueError('No text found')
    except (BadZipFile, KeyError, ValueError, ElementTree.ParseError, RuntimeError, NotImplementedError):
        raise HTTPException(400, 'This Word document cannot be previewed. Download the original file to open it.')
    output = BytesIO()
    styles = getSampleStyleSheet()
    styles['BodyText'].leading = 15
    story = [Paragraph('Word document — text preview', styles['Heading2']), Paragraph('Download the original document for its full formatting and images.', styles['BodyText']), Spacer(1, 16)]
    for text in paragraphs:
        # Keep long unbroken strings from overflowing the preview page.
        safe = escape(text).replace('\n', '<br/>')
        story.extend([Paragraph(safe, styles['BodyText']), Spacer(1, 6)])
    SimpleDocTemplate(output, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=42, bottomMargin=42).build(story)
    return output.getvalue()

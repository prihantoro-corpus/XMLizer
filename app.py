import streamlit as st
import chardet
import re
from lxml import etree
from io import BytesIO
import zipfile
import os
import openpyxl

st.set_page_config(page_title="XMLizer", layout="centered")

st.title("🧩 XMLizer")
st.caption("Convert text or documents into clean, sentence-based XML")

# --------------------------------------------------
# Sidebar Options
# --------------------------------------------------

st.sidebar.header("Processing Options")
opt_escape = st.sidebar.checkbox("Escape XML entities", value=True)
opt_clean = st.sidebar.checkbox("Clean illegal characters", value=True)
opt_split = st.sidebar.checkbox("Sentence split", value=True)
opt_wrap = st.sidebar.checkbox("XML wrap", value=True)
opt_validate = st.sidebar.checkbox("Validate and repair", value=True)

# --------------------------------------------------
# Utilities
# --------------------------------------------------

def detect_and_decode(file_bytes):
    result = chardet.detect(file_bytes)
    encoding = result.get("encoding", "utf-8")
    try:
        text = file_bytes.decode(encoding, errors="replace")
    except Exception:
        text = file_bytes.decode("utf-8", errors="replace")
        encoding = "utf-8"
    return text, encoding


def clean_illegal_xml_chars(text):
    illegal_xml_re = re.compile(
        r"[\x00-\x08\x0B\x0C\x0E-\x1F\uD800-\uDFFF\uFFFE\uFFFF]"
    )
    return illegal_xml_re.sub("", text)


def escape_xml_entities(text):
    return (
        text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;")
    )


def sentence_split(text):
    text = re.sub(r"\s+", " ", text.strip())
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return [s for s in sentences if s.strip()]


def wrap_as_xml(sentences, doc_attrs=None):
    blocks = []
    for i, sent in enumerate(sentences, start=1):
        blocks.append(f"<s n=\"{i}\">\n{sent}\n</s>")

    body = "\n".join(blocks)

    if doc_attrs:
        attr_str = " ".join(
            f'{k}="{escape_xml_entities(str(v))}"' for k, v in doc_attrs.items()
        )
        doc_open = f"<document {attr_str}>"
    else:
        doc_open = "<document>"

    return f"""<?xml version="1.0" encoding="UTF-8"?>
{doc_open}
{body}
</document>
"""


def validate_and_repair_xml(xml_text):
    parser = etree.XMLParser(recover=True)
    tree = etree.fromstring(xml_text.encode("utf-8"), parser)
    return etree.tostring(
        tree,
        encoding="utf-8",
        xml_declaration=True
    ).decode("utf-8")


def limited_preview(xml_text, head=5, mid=5, tail=5):
    lines = xml_text.splitlines()
    total = len(lines)

    if total <= head + mid + tail:
        return xml_text

    middle_start = max((total // 2) - (mid // 2), head)
    middle_end = middle_start + mid

    preview_lines = (
        lines[:head]
        + ["..."]
        + lines[middle_start:middle_end]
        + ["..."]
        + lines[-tail:]
    )

    return "\n".join(preview_lines)


def process_single_text(text, doc_attrs=None):
    if opt_escape:
        text = escape_xml_entities(text)
    if opt_clean:
        text = clean_illegal_xml_chars(text)
    if opt_split:
        sentences = sentence_split(text)
    else:
        stripped = text.strip()
        sentences = [stripped] if stripped else []

    if opt_wrap:
        result = wrap_as_xml(sentences, doc_attrs=doc_attrs)
        if opt_validate:
            result = validate_and_repair_xml(result)
    else:
        result = "\n".join(sentences)

    return result, len(sentences)


def sanitize_attr_token(value):
    return re.sub(r"\s+", "_", str(value).strip())


def parse_metadata_excel(excel_bytes):
    wb = openpyxl.load_workbook(BytesIO(excel_bytes), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    if not rows:
        return {}

    headers = rows[0]
    attr_keys = [
        sanitize_attr_token(h) if h is not None else f"attr_{idx}"
        for idx, h in enumerate(headers[1:], start=1)
    ]

    metadata_map = {}
    for row in rows[1:]:
        if not row or row[0] is None:
            continue
        filename = str(row[0]).strip()
        if not filename:
            continue
        attrs = {}
        for idx, key in enumerate(attr_keys, start=1):
            if idx < len(row) and row[idx] is not None and str(row[idx]).strip() != "":
                attrs[key] = sanitize_attr_token(row[idx])
        metadata_map[filename] = attrs

    return metadata_map

# --------------------------------------------------
# UI
# --------------------------------------------------

tab_standard, tab_doc_level = st.tabs(["Standard XML", "Document-level XML"])

with tab_standard:
    input_mode = st.radio(
        "Input mode",
        ["Direct text input", "Upload file(s)"],
        horizontal=True
    )

    outputs = []

    if input_mode == "Direct text input":
        text = st.text_area(
            "Paste your text here",
            height=250,
            placeholder="Paste any text here..."
        )

        if text.strip():
            xml, count = process_single_text(text)
            outputs.append(("input_text.xml", xml, count))

    else:
        uploaded_files = st.file_uploader(
            "Upload one or more documents",
            type=None,
            accept_multiple_files=True
        )

        if uploaded_files:
            for f in uploaded_files:
                raw_text, enc = detect_and_decode(f.read())
                st.success(f"{f.name}: {enc} → UTF-8")

                xml, count = process_single_text(raw_text)

                xml_name = os.path.splitext(f.name)[0] + ".xml"
                outputs.append((xml_name, xml, count))

    # --------------------------------------------------
    # Output
    # --------------------------------------------------

    if outputs:
        total_sentences = sum(o[2] for o in outputs)
        st.info(f"Processed **{len(outputs)} document(s)** · **{total_sentences} sentences**")

        # Preview FIRST file only (never merged)
        with st.expander("🔍 XML Preview (limited)"):
            st.code(limited_preview(outputs[0][1]), language="xml")

        # One document → one XML
        if len(outputs) == 1:
            name, xml, _ = outputs[0]
            st.download_button(
                label="⬇️ Download XML",
                data=xml.encode("utf-8"),
                file_name=name,
                mime="application/xml"
            )

        # Multiple documents → ZIP (flat, separated)
        else:
            zip_buffer = BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as z:
                for name, xml, _ in outputs:
                    z.writestr(name, xml)

            zip_buffer.seek(0)

            st.download_button(
                label="⬇️ Download ZIP (separate XMLs)",
                data=zip_buffer,
                file_name="xmlizer_output.zip",
                mime="application/zip"
            )

with tab_doc_level:
    st.caption("Upload corpus (.txt) and metadata Excel (.xlsx) to add attributes to `<document>`.")

    corpus_files = st.file_uploader(
        "Upload corpus files (.txt)",
        type=["txt"],
        accept_multiple_files=True,
        key="doc_level_corpus"
    )

    meta_file = st.file_uploader(
        "Upload metadata Excel (.xlsx)",
        type=["xlsx", "xlsm"],
        accept_multiple_files=False,
        key="doc_level_meta"
    )

    if st.button("Process data"):
        if not corpus_files or not meta_file:
            st.warning("Please upload both corpus (.txt) files and a metadata Excel (.xlsx) file.")
        else:
            metadata_map = parse_metadata_excel(meta_file.read())
            doc_outputs = []

            for f in corpus_files:
                raw_text, enc = detect_and_decode(f.read())
                stem = os.path.splitext(f.name)[0]
                doc_attrs = metadata_map.get(f.name) or metadata_map.get(stem) or {}

                if not doc_attrs:
                    st.warning(f"{f.name}: metadata not found in Excel, using empty <document>.")
                else:
                    st.success(f"{f.name}: {enc} → UTF-8 (metadata attached)")

                xml, count = process_single_text(raw_text, doc_attrs=doc_attrs)
                xml_name = stem + ".xml"
                doc_outputs.append((xml_name, xml, count))

            if doc_outputs:
                total_sentences = sum(o[2] for o in doc_outputs)
                st.info(f"Processed **{len(doc_outputs)} document(s)** · **{total_sentences} sentences**")

                with st.expander("🔍 XML Preview (limited)"):
                    st.code(limited_preview(doc_outputs[0][1]), language="xml")

                zip_buffer = BytesIO()
                with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as z:
                    for name, xml, _ in doc_outputs:
                        z.writestr(name, xml)

                zip_buffer.seek(0)

                st.download_button(
                    label="⬇️ Download ZIP",
                    data=zip_buffer,
                    file_name="document_level_xml.zip",
                    mime="application/zip",
                    key="doc_level_download"
                )




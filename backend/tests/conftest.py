from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


@pytest.fixture
def make_pdf():
    def build(*page_texts: str | None, password: str | None = None) -> bytes:
        writer = PdfWriter()
        for page_text in page_texts:
            page = writer.add_blank_page(width=250, height=100)
            if page_text is None:
                continue
            font = DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            })
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 12 68 Td ({page_text}) Tj ET".encode("ascii"))
            page.replace_contents(stream)

        if password is not None:
            writer.encrypt(password)
        with BytesIO() as output:
            writer.write(output)
            return output.getvalue()

    return build

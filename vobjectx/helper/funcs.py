import codecs
import xml.etree.ElementTree as ETree
from random import randint

from .constants import Character as Char
from .imports_ import Iterator, lru_cache


def get_random_int(max_digit=5) -> int:
    return randint(0, 10**max_digit)


def to_list(string_or_list) -> list:
    """Turn a string or array value into a list"""
    return [string_or_list] if isinstance(string_or_list, str) else string_or_list


def backslash_escape(s: str) -> str:
    s = s.replace(Char.CRLF, "\n").replace(Char.CR, "\n")
    return s.translate(str.maketrans({"\\": "\\\\", ";": "\\;", ",": "\\,", "\n": "\\n"}))


@lru_cache()
def cached_print(*x):
    print(*x)


def split_by_size(text: str, byte_size: int) -> Iterator[str]:
    """
    Fold text into physical lines of at most byte_size octets (the leading space of a continuation line included).
    A cut never falls inside a UTF-8 character; a character wider than the room goes whole on its own line.
    """
    encoded = memoryview(text.encode())
    total_size = len(encoded)
    start, room = 0, byte_size  # room: octets left on the current physical line
    while total_size - start > room:
        end = start + room
        while end > start and (encoded[end] & 0xC0) == 0x80:
            end -= 1

        if end == start:  # not even one character fits: take it whole, so folding always advances
            if start == 0:  # as char-by-char folding does, fold before it even at the very start
                yield "\r\n "
            end += 1
            while end < total_size and (encoded[end] & 0xC0) == 0x80:
                end += 1
        yield encoded[start:end].tobytes().decode() + ("\r\n " if end < total_size else "")
        start, room = end, byte_size - 1
    yield encoded[start:].tobytes().decode()


def byte_decoder(text: str | bytes, encoding="base64") -> bytes:
    if isinstance(text, str):
        text = text.encode()
    return codecs.decode(text, encoding)  # noqa: ide FP


def byte_encoder(text: str | bytes, encoding="base64") -> bytes:
    if isinstance(text, str):
        text = text.encode()
    return codecs.encode(text, encoding)  # noqa


def pretty_xml(xml_str: str, indent: int) -> str:
    root = ETree.fromstring(xml_str)
    ETree.indent(root, space=" " * indent)
    return ETree.tostring(root, encoding="unicode")

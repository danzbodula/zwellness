"""What a personal detail looks like in a search. Search checks every query against these before it leaves
(core\\research\\web_answer.py). The checks are a backstop, not the main protection."""

import re

EMAIL = re.compile(r"\S+@\S+")
DATE = re.compile(r"\b\d{1,4}[/-]\d{1,2}(?:[/-]\d{1,4})?\b")
UNIT_VALUE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|ng|pg|ml|dl|iu|mmol|nmol|%)", re.IGNORECASE)
PATIENT_WORDS = re.compile(
    r"\b(?:my|her|his|client|clients|patient|patients|mrs?|ms|dob|born|years?\s+old)\b", re.IGNORECASE
)

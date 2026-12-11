"""Small async client for the official Google Cloud Translation Basic API."""

from dataclasses import dataclass
from html import unescape
from typing import Any

import httpx

from gdo.base.TranslationPolicy import TranslationErrorMode


class GTranslateError(RuntimeError):
    """Google Translate could not provide a usable translation."""


@dataclass(frozen=True, slots=True)
class Translation:
    text: str
    source_language: str


class GTranslate:
    """Translate text through an explicitly configured Cloud API key."""

    AUTO = 'auto'
    URL = 'https://translation.googleapis.com/language/translate/v2'

    @classmethod
    async def translate(cls, text: str, source: str = AUTO, target: str = 'en', api_key: str = '',
                        *, on_error: TranslationErrorMode | str = TranslationErrorMode.RAISE) -> Translation:
        on_error = TranslationErrorMode(on_error)
        if not text:
            return Translation('', source)
        try:
            return cls.parse_response(await cls._request(text, source, target, api_key), source)
        except GTranslateError as error:
            return Translation(on_error.fallback(text, error), source)

    @classmethod
    async def translate_many(cls, texts, source: str = AUTO, target: str = 'en', api_key: str = '',
                             *, on_error: TranslationErrorMode | str = TranslationErrorMode.RAISE) -> list[Translation]:
        on_error = TranslationErrorMode(on_error)
        texts = list(texts)
        if not texts:
            return []
        if len(texts) > 128 or any(not isinstance(text, str) or not text.strip() for text in texts):
            raise GTranslateError('Invalid translation batch.')
        try:
            payload = await cls._request(texts, source, target, api_key)
            try:
                entries = payload['data']['translations']
                if not isinstance(entries, list) or len(entries) != len(texts):
                    raise TypeError
            except (KeyError, TypeError) as error:
                raise GTranslateError('Google Translate returned an incomplete translation batch.') from error
            return [cls._parse_entry(entry, source) for entry in entries]
        except GTranslateError as error:
            return [Translation(on_error.fallback(text, error), source) for text in texts]

    @classmethod
    async def _request(cls, query, source, target, api_key):
        if not api_key:
            raise GTranslateError('Google Cloud Translation API is not configured.')
        request = {'q': query, 'target': target, 'format': 'text'}
        if source != cls.AUTO:
            request['source'] = source
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(cls.URL, params={'key': api_key}, json=request)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as error:
            raise GTranslateError(f'Google Translate request failed (HTTP {error.response.status_code}).') from None
        except httpx.HTTPError:
            # httpx errors can include the request URL and its API key.
            raise GTranslateError('Google Translate request failed.') from None
        except ValueError as error:
            raise GTranslateError('Google Translate returned invalid JSON.') from error

    @classmethod
    def parse_response(cls, payload: Any, source: str = AUTO) -> Translation:
        try:
            entry = payload['data']['translations'][0]
        except (IndexError, KeyError, TypeError) as error:
            raise GTranslateError('Google Translate returned an unknown response format.') from error
        return cls._parse_entry(entry, source)

    @staticmethod
    def _parse_entry(translation, source):
        try:
            text = unescape(translation['translatedText'])
            source_language = translation.get('detectedSourceLanguage', source)
        except (IndexError, KeyError, TypeError) as error:
            raise GTranslateError('Google Translate returned an unknown response format.') from error
        if not text.strip() or not isinstance(source_language, str):
            raise GTranslateError('Google Translate returned no translation.')
        return Translation(text, source_language)

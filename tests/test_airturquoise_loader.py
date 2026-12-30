"""Tests for reading the parameters of Air Turquoise reports. No PDFs, OCR or database needed."""
import asyncio
from types import SimpleNamespace

import pytest

from glider_tests_app import airturquoise_loader as loader

LAYOUT_TEXT = """
Test pilot                                    Victor Chinen Cirilli      Claude Thurnheer

Harness                                       Niviuk Makan M             Niviuk Makan M
Harness to risers distance [cm]               41                         41
Distance between risers [cm]                  40                         44

Total weight in flight [kg]                   65                         85
"""
EXPECTED = {
    'item_name': 'Wing S',
    'testpilots': 'Victor Chinen Cirilli Claude Thurnheer',
    'harnesses': 'Niviuk Makan M Niviuk Makan M',
    'depth_min': '41', 'depth_max': '41',
    'width_min': '40', 'width_max': '44',
    'weight_min': '65', 'weight_max': '85',
}


@pytest.fixture
def pdftotext(monkeypatch):
    """Replace pdftotext; set .text to change what it returns."""
    fake = SimpleNamespace(text=LAYOUT_TEXT)
    monkeypatch.setattr(loader, 'which', lambda name: f'/usr/bin/{name}')
    monkeypatch.setattr(loader.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(stdout=fake.text))
    return fake


def test_layout_params(pdftotext):
    assert loader.extract_layout_params('Wing S', 'wing.pdf') == EXPECTED


def test_incomplete_layout_params_are_rejected(pdftotext):
    pdftotext.text = LAYOUT_TEXT.replace('distance [cm]               41', 'distance [cm]               A')
    assert loader.extract_layout_params('Wing S', 'wing.pdf') is None


def test_param_data_falls_back_to_layout_text(pdftotext, monkeypatch):
    async def jumbled_rows(item_name, filename):
        return ['Test pilot', 'Harness', 'Harness to risers distance [cm]', '41', '41']
    monkeypatch.setattr(loader, 'extract_textrows', jumbled_rows)
    assert asyncio.run(loader.extract_param_data('Wing S', 'wing.pdf')) == EXPECTED

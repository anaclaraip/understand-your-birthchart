"""
interpretations — turning a calculated chart into readable explanations.

This package never calculates anything astronomical. It receives the finished
chart dictionary from chart.py and combines it with the authored content in
`content/`. Every sentence it builds refers to a placement, house or aspect
that is present in that dictionary, so it cannot invent one.

Text may contain glossary markers like [[orb]] or [[Ascendant]]. The frontend
turns them into tooltips using the glossary that is sent alongside.
"""

from .engine import build_readings, glossary

__all__ = ["build_readings", "glossary"]

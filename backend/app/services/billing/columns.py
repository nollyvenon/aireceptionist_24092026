"""Writes to the billing models' columns, for type checking.

The shared models declare their columns with the classic Column() form. A type checker reads an
instance attribute of such a model as Column[T], so assigning a plain str, datetime or UUID to it is
reported as an error even though the ORM stores the value correctly. assign() sets the same attributes
at runtime, and its values are typed as object, so the billing code can write the values it has.
Reads that cross into typed code use typing.cast at the call site, which has no runtime effect.
"""

from __future__ import annotations


def assign(row: object, **values: object) -> None:
    """Set the given columns on an ORM instance, exactly as attribute assignment would."""
    for name, value in values.items():
        setattr(row, name, value)

from src.interpreter.functions.matching import type_, numeric, logic, special
from src.interpreter.functions.matching.is_ import Is


def register_all(interp) -> None:
    for mod in (type_, numeric, logic, special):
        mod.register(interp)

    interp.register(Is(interp))

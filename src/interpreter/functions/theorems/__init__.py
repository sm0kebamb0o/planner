from src.interpreter.functions.theorems.calls import Achieve, Draw, Change, Apply, Goal
from src.interpreter.functions.theorems.control import Getposs, Getrec, Putrec, Unique
from src.interpreter.functions.theorems.properties import Geth, Puth, PermanentPuth, TheoremPropertyMatcher


def register(interp) -> None:
    for handler in (Achieve, Draw, Change, Apply, Goal, Getposs, Getrec, Putrec, Unique,
                    Geth, Puth, PermanentPuth, TheoremPropertyMatcher):
        interp.register(handler(interp))

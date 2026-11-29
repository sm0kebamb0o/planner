from src.interpreter.functions.database.mutations import Assert, Data, Db, Erase, PermanentAssert, PermanentErase
from src.interpreter.functions.database.output import Dump
from src.interpreter.functions.database.properties import Geta, Puta, PermanentPuta
from src.interpreter.functions.database.search import Candidates, Search, Search1


def register(interp) -> None:
    for handler in (Assert, PermanentAssert, Erase, PermanentErase, Data, Db,
                    Search, Search1, Candidates, Geta, Puta, PermanentPuta, Dump):
        interp.register(handler(interp))

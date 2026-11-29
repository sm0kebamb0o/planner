from src.interpreter.control_flow import EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.utils import as_int, as_list
from src.interpreter.values import NIL, PlannerList, T, Value


def _element(index, value, interp) -> Value:
    n = as_int("ELEM", index, float_digits=interp._float_digits)
    lst = as_list("ELEM", value, float_digits=interp._float_digits)
    ln = len(lst.elements)
    if n == 0 or abs(n) > ln:
        raise PlannerRuntimeError(f"ELEM: индекс {n} за пределами списка длины {ln}")
    idx = (n - 1) if n > 0 else (ln + n)
    return lst.elements[idx]


class Elem(InterpreterFunction):
    name = "ELEM"
    signature = ArgumentSchema.subr("index", "list")

    def execute(self, args: tuple) -> EvalStream:
        yield _element(*args, self.interpreter)


class Index(InterpreterFunction):
    name = "INDEX"
    signature = ArgumentSchema.subr("list", "index", rest="indices")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        result: Value = args[0]
        for n_val in args[1:]:
            result = _element(n_val, result, interp)
        yield result


class ListRest(InterpreterFunction):
    name = "REST"
    signature = ArgumentSchema.subr("index", "list")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        n = as_int("REST", args[0], float_digits=interp._float_digits)
        lst = as_list("REST", args[1], float_digits=interp._float_digits)
        ln = len(lst.elements)
        if abs(n) > ln:
            raise PlannerRuntimeError(f"REST: |n|={abs(n)} превышает длину списка {ln}")
        new_elems = lst.elements[n:] if n >= 0 else lst.elements[:ln + n]
        yield PlannerList(elements=new_elems, kind=lst.kind)


class Head(InterpreterFunction):
    name = "HEAD"
    signature = ArgumentSchema.subr("index", "list")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        n = as_int("HEAD", args[0], float_digits=interp._float_digits)
        lst = as_list("HEAD", args[1], float_digits=interp._float_digits)
        ln = len(lst.elements)
        if abs(n) > ln:
            raise PlannerRuntimeError(f"HEAD: |n|={abs(n)} превышает длину списка {ln}")
        new_elems = lst.elements[:n] if n >= 0 else lst.elements[ln + n:]
        yield PlannerList(elements=new_elems, kind=lst.kind)


class Length(InterpreterFunction):
    name = "LENGTH"
    signature = ArgumentSchema.subr("list")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield len(as_list("LENGTH", args[0], float_digits=interp._float_digits).elements)


class Memb(InterpreterFunction):
    name = "MEMB"
    signature = ArgumentSchema.subr("element", "list")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        e = args[0]
        lst = as_list("MEMB", args[1], float_digits=interp._float_digits)
        for i, elem_ in enumerate(lst.elements, start=1):
            if elem_ == e:
                yield i
                return
        yield NIL


class Fin(InterpreterFunction):
    name = "FIN"
    signature = ArgumentSchema.subr("element_name", "list_name")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        i1, i2 = args[0], args[1]
        if not isinstance(i1, str) or not isinstance(i2, str):
            raise PlannerRuntimeError("FIN: аргументы должны быть именами переменных")
        lst = interp.env.get_local(i2)
        if isinstance(lst, PlannerList) and lst.elements:
            interp._record_undo_local(i1)
            interp._record_undo_local(i2)
            interp.env.set_local(i1, lst.elements[0])
            interp.env.set_local(i2, PlannerList(elements=lst.elements[1:], kind=lst.kind))
            yield NIL
            return
        yield T


def register(interp) -> None:
    interp.register(Elem(interp))
    interp.register(Index(interp))
    interp.register(ListRest(interp))
    interp.register(Head(interp))
    interp.register(Length(interp))
    interp.register(Memb(interp))
    interp.register(Fin(interp))

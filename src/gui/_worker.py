import sys

from src.interpreter import PlannerInterpreter, PlannerRuntimeError
from src.lexer import Lexer, LexerError
from src.parser.parser import PlannerParser, ParseError


def main() -> int:
    try:
        token_groups = Lexer(sys.stdin.read()).tokenize()
        program = PlannerParser().parse(token_groups)
        PlannerInterpreter().run(program)
    except LexerError as exc:
        message = f"Лексическая ошибка: {exc}"
    except ParseError as exc:
        message = f"Синтаксическая ошибка: {exc}"
    except PlannerRuntimeError as exc:
        message = f"Ошибка выполнения: {exc}"
    except Exception as exc:
        message = f"Внутренняя ошибка: {type(exc).__name__}: {exc}"
    else:
        return 0

    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

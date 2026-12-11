import re

JACK_CODE_SIMPLE = '''

class Simple {
    static int test;

    function void test() {
        var int x;
        let test = 1;
        let x = 2 + x;
    }
}

'''

JACK_CODE = """
class Counter {
    static int total;       // общая для всех объектов
    field int value;        // своя у каждого объекта

    constructor Counter new(int start) {
        let value = start;
        let total = total + 1;
        return this;
    }

    method void add(int n) {
        var int i;
        let i = 0;
        while (i < n) {
            let value = value + 1;
            let i = i + 1;
        }
        return;
    }

    method void addTwice(int n) {
        do add(n);          // вызов своего метода
        do add(n);
        return;
    }

    method int max(int other) {
        if (value > other) {
            return value;
        } else {
            return other;
        }
    }

    function int twice(int a) {
        return a * 2;
    }

    function void main() {
        var Counter c;
        let c = Counter.new(5);             // вызов конструктора
        do c.add(3);                        // вызов метода объекта
        do c.addTwice(1);
        do Output.printInt(c.max(4));       // вызов функции ОС
        do Output.printInt(Counter.twice(21));
        return;
    }
}
"""


OPERATIONS = {
    '+': 'add',
    '-': 'sub',
    '*': 'call Math.multiply 2',    # 2 это число аргументов
    '/': 'call Math.divide 2',
    '&': 'and',
    '|': 'or',
    '<': 'lt',
    '>': 'gt',
    '=': 'eq',
}


class compiler:

    def __init__(self, source):
        tokens = re.findall(
            r'//[^\n]*|/\*.*?\*/|"[^"\n]*"|[A-Za-z_]\w*|[0-9]+|[{}()\[\].,;+\-*/&|<>=~]',
            source,
            re.DOTALL
        )
        self.tokens = [t for t in tokens if not t.startswith('//') and not t.startswith('/*')]
        self.pos = 0        # какой токен читаем сейчас
        self.vm = []        # сюда складываем VM-команды

        self.class_name = ''

        self.field_vars = {}
        self.field_count = 0

        self.static_vars = {}
        self.static_count = 0


        self.local_vars = {}
        self.local_count = 0

        self.argument_vars = {}
        self.argument_count = 0

        self.current_function_kind = None

    # ------------------------------------------------------------------
    # Работа с токенами
    # ------------------------------------------------------------------

    def current(self):
        # Текущий токен (или None, если код закончился).
        if self.pos >= len(self.tokens):
            return None
        return self.tokens[self.pos]


    def peek(self):
        # Токен после текущего. Нужен, чтобы отличить x, x[...], x(...), x.y(...)
        if self.pos + 1 >= len(self.tokens):
            return None
        return self.tokens[self.pos + 1]


    def consume(self, expected=None):
        # Прочитать токен и перейти к следующему.
        # Если ждали конкретный токен, а пришёл другой, это синтаксическая ошибка.
        token = self.current()

        if token is None:
            raise SyntaxError('Неожиданный конец кода')

        if expected is not None and token != expected:
            raise SyntaxError(f'Ожидалось {expected}, получено {token}')

        self.pos += 1
        return token


    def emit(self, *commands):
        # Записать VM-команды в результат.
        self.vm.extend(commands)

    # ------------------------------------------------------------------
    # Класс и подпрограммы
    # ------------------------------------------------------------------

    def compile_class(self):
        self.consume('class')
        self.class_name = self.consume()
        self.consume('{')

        while self.current() in ['field', 'static']:
            self.compile_class_var_dec()

        while self.current() in ['constructor', 'method', 'function']:
            self.compile_subroutine_dec()
        

    def compile_class_var_dec(self):
        var_kind = self.consume()
        var_type = self.consume()

        while True:
            name = self.consume()

            if var_kind == 'field':
                self.field_vars[name] = self.field_count
                self.field_count += 1
            else:
                self.static_vars[name] = self.static_count
                self.static_count += 1

            if self.current() != ',':
                break
            self.consume(',')
        self.consume(';')



    def compile_subroutine_dec(self):
        self.local_vars = {}
        self.local_count = 0

        self.argument_vars = {}
        self.argument_count = 0

        function_kind = self.consume()
        self.current_function_kind = function_kind
        return_type = self.consume()
        function_name = self.consume()


        if function_kind == 'method':
            self.argument_vars['this'] = self.argument_count
            self.argument_count += 1

        self.consume('(')
        self.compile_parameters()
        self.consume(')')
        self.consume('{')

        while self.current() == 'var':
            self.compile_var()

        print(self.local_vars)

        self.emit(f'function {self.class_name}.{function_name} {self.local_count}')
        if function_kind == 'constructor':
            # Объекта еще нет. Просим у ОС память под все поля
            # и записываем ее в адрес Pointer 0
            self.emit(f'push constant {self.field_count}')
            self.emit('call Memory.alloc 1')
            self.emit('pop pointer 0')
        elif function_kind == 'method':
            self.emit('push argument 0')
            self.emit('pop pointer 0')

        self.compile_statements()
        self.consume('}')


    def compile_parameters(self):
        # (int a, int b)   Кода не порождает, заполняет таблицу.
        if self.current() == ')':
            return

        while True:
            param_type = self.consume()
            name = self.consume()

            self.argument_vars[name] = self.argument_count
            self.argument_count += 1

            if self.current() != ',':
                break
            self.consume(',')


    def compile_var(self):
        self.consume('var')
        var_type = self.consume()

        while True:
            name = self.consume()

            self.local_vars[name] = self.local_count
            self.local_count += 1

            if self.current() != ',':
                break
            self.consume(',')
        self.consume(';')

    # ------------------------------------------------------------------
    # ОПЕРАТОРЫ (let, if, while, do, return)
    # ------------------------------------------------------------------

    def compile_statements(self):
        while self.current() in ['let', 'if', 'while', 'return', 'do']:
            if self.current() == 'let':
                self.compile_let()


    def compile_let(self):
        # let x = выражение
        # Сначала считаем правую часть (результат окажется на вершине стека)
        # потом pop в переменную
        self.consume('let')
        name = self.consume()

        self.consume('=')
        self.compile_expression()
        self.consume(';')

        if name in self.local_vars:
            index = self.local_vars[name]
            self.emit(f'pop local {index}')
        elif name in self.argument_vars:
            self.emit(f'pop argument {self.argument_vars[name]}')
        elif name in self.field_vars:
            if self.current_function_kind == 'function':
                raise SyntaxError(f'Поле {name} нельзя использовать внутри function')
            self.emit(f'pop this {self.field_vars[name]}')
        elif name in self.static_vars:
            self.emit(f'pop static {self.static_vars[name]}')
        else:
            raise SyntaxError(f'Неизвестная переменная: {name}')


    # ------------------------------------------------------------------
    # Выражения
    # ------------------------------------------------------------------

    def compile_expression(self):
        # term (op term)*
        # Постфиксная запись: левый операнд, правый операнд, потом операция
        # Для 2 + 3 получиться: push 2 push 3 add
        self.compile_term()

        while self.current() in OPERATIONS:
            operator = self.consume()
            self.compile_term()
            self.emit(OPERATIONS[operator])

    def compile_term(self):
        token = self.current()

        if token is None:
            raise SyntaxError('Ожидалось выражение')

        if token.isdigit():
            self.consume()
            self.emit(f'push constant {token}')
        
        elif token.startswith('"'):
            raise SyntaxError('Строки в мини-компиляторе не реализованы (упражнение)')

        elif token == 'true':
            self.consume()
            self.emit('push constant 0', 'not')

        elif token == 'false':
            self.consume()
            self.emit('push constant 0')

        elif token == 'this':
            self.consume()
            self.emit('push pointer 0')

        elif token == '(':
            self.consume('(')
            self.compile_expression()
            self.consume(')')

        elif token == '-':
            self.consume('-')
            self.compile_term()
            self.emit('neg')

        elif token == '~':
            self.consume('~')
            self.compile_term()
            self.emit('not')

        elif token[0].isalpha() or token[0] == '_':
            next_token = self.peek()

            if next_token == '[':
                raise SyntaxError('Массивы еще не реализованы')

            elif next_token == '(' or next_token == '.':
                self.compile_call()

            else:
                self.consume()

                if token in self.local_vars:
                    index = self.local_vars[token]
                    self.emit(f'push local {index}')
                elif token in self.argument_vars:
                    self.emit(f'push argument {self.argument_vars[token]}')
                elif token in self.field_vars:
                    if self.current_function_kind == 'function':
                        raise SyntaxError(f'Поле {token} нельзя использовать внутри function')
                    index = self.field_vars[token]
                    self.emit(f'push this {index}')
                elif token in self.static_vars:
                    self.emit(f'push static {self.static_vars[token]}')
                else:
                    raise SyntaxError(f'Неизвестная переменная {token}')
        else:
            raise SyntaxError(f'Неожиданный токен в выражении: {token}')

    def compile_call(self):
        pass






def main():
    comp = compiler(JACK_CODE_SIMPLE)
    comp.compile_class()

    for line in comp.vm:
        print(line)


main()
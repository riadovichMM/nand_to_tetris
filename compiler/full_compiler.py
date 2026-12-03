import os
import re
import sys


JACK_CODE = """
class Simple {
    field int x;
    static int y;

    method int calculate(int a, int b) {
        let x = 2 + 3;
        let y = 1;
        return x;
    }

    method int get_x() {
        return x;
    }

    function int get_y() {
        return y;
    }
}
"""

# второй пример: if/else, while, вызовы функций
JACK_CODE_2 = """
class Demo {
    function int max(int a, int b) {
        var int result;
        if (a > b) {
            let result = a;
        } else {
            let result = b;
        }
        return result;
    }

    function int sum(int n) {
        var int i, total;
        let i = 1;
        let total = 0;
        while (i < (n + 1)) {
            let total = total + i;
            let i = i + 1;
        }
        return total;
    }

    function void main() {
        do Output.printInt(Demo.max(3, 9));
        do Output.printInt(Demo.sum(10));
        return;
    }
}
"""


class compiler:

    def __init__(self, jack_code):
        self.jack_code = jack_code

        # режем код на токены
        # комментарии тоже находим регуляркой, чтобы // внутри строки
        # в кавычках не считался комментарием
        self.tokens = re.findall(
            r'//[^\n]*|/\*.*?\*/|"[^"\n]*"|[A-Za-z_]\w*|[0-9]+|[{}()\[\].,;+\-*/&|<>=~]',
            jack_code,
            re.DOTALL
        )
        # теперь выбрасываем комментарии
        self.tokens = [t for t in self.tokens if not t.startswith('//') and not t.startswith('/*')]

        self.marked_tokens = []
        self.vm_code = []
        self.pos = 0

        self.class_name = ''
        self.subroutine_kind = None  # constructor, function или method

        self.keywords = [
            'class', 'constructor', 'function', 'method',
            'field', 'static', 'var',
            'int', 'char', 'boolean', 'void',
            'true', 'false', 'null', 'this',
            'let', 'do', 'if', 'else', 'while', 'return',
        ]

        self.symbols = [
            '{', '}', '(', ')', '[', ']',
            '.', ',', ';',
            '+', '-', '*', '/', '&', '|',
            '<', '>', '=', '~',
        ]

        # таблицы переменных: имя -> [тип, вид, номер]
        self.class_symbols = {}        # static и field
        self.sub_symbols = {}          # arg и var

        self.static_count = 0
        self.field_count = 0
        self.arg_count = 0
        self.var_count = 0

        # счётчик для меток if и while
        self.label_count = 0

        self.mark_tokens()


    # ---------- токены ----------

    def mark_tokens(self):
        for token in self.tokens:
            if token in self.keywords:
                self.marked_tokens.append(['keyword', token])
            elif token in self.symbols:
                self.marked_tokens.append(['symbol', token])
            elif token.startswith('"'):
                # строку храним без кавычек
                self.marked_tokens.append(['stringConstant', token[1:-1]])
            elif token.isdigit():
                self.marked_tokens.append(['integerConstant', token])
            else:
                self.marked_tokens.append(['identifier', token])


    def current(self):
        if self.pos >= len(self.marked_tokens):
            return [None, None]
        return self.marked_tokens[self.pos]


    def peek(self):
        # токен, который идёт после текущего
        if self.pos + 1 >= len(self.marked_tokens):
            return [None, None]
        return self.marked_tokens[self.pos + 1]


    def check(self, value):
        # текущий токен это ключевое слово или символ с таким значением?
        # (тип проверяем, чтобы строка ")" не принималась за скобку)
        token_type, token_value = self.current()
        return token_type in ['keyword', 'symbol'] and token_value == value


    def emit(self, command):
        self.vm_code.append(command)


    def consume(self, type=None, value=None):
        current_token = self.current()

        if type is None and value is None:
            self.pos += 1
            return current_token

        if type and type != current_token[0]:
            raise Exception("Types do not match expect: {} current: {} (token {})".format(type, current_token[0], self.pos))
        if value and value != current_token[1]:
            raise Exception("Values do not match expect: {} current: {} (token {})".format(value, current_token[1], self.pos))
        self.pos += 1
        return current_token


    # ---------- таблица символов ----------

    def define(self, name, var_type, kind):
        if kind == 'static':
            self.class_symbols[name] = [var_type, kind, self.static_count]
            self.static_count += 1
        elif kind == 'field':
            self.class_symbols[name] = [var_type, kind, self.field_count]
            self.field_count += 1
        elif kind == 'arg':
            self.sub_symbols[name] = [var_type, kind, self.arg_count]
            self.arg_count += 1
        elif kind == 'var':
            self.sub_symbols[name] = [var_type, kind, self.var_count]
            self.var_count += 1


    def find(self, name):
        # сначала ищем среди переменных подпрограммы, потом среди переменных класса
        if name in self.sub_symbols:
            return self.sub_symbols[name]
        if name in self.class_symbols:
            return self.class_symbols[name]
        return None


    def segment(self, kind):
        # вид переменной -> сегмент памяти VM
        if kind == 'static':
            return 'static'
        if kind == 'field':
            return 'this'
        if kind == 'arg':
            return 'argument'
        return 'local'


    def get_variable(self, name):
        symbol = self.find(name)

        if symbol is None:
            raise Exception("Unknown variable: {}".format(name))
        if symbol[1] == 'field' and self.subroutine_kind == 'function':
            raise Exception("Field '{}' cannot be used inside a function".format(name))

        return symbol


    def push_var(self, name):
        symbol = self.get_variable(name)
        self.emit(f'push {self.segment(symbol[1])} {symbol[2]}')


    def pop_var(self, name):
        symbol = self.get_variable(name)
        self.emit(f'pop {self.segment(symbol[1])} {symbol[2]}')


    # ---------- класс ----------

    # точка входа
    def compile(self):
        self.consume('keyword', 'class')
        self.class_name = self.consume('identifier')[1]
        self.consume('symbol', '{')

        while self.check('field') or self.check('static'):
            self.compile_class_var_dec()

        while self.check('constructor') or self.check('function') or self.check('method'):
            self.compile_subroutine_dec()

        self.consume('symbol', '}')


    def compile_class_var_dec(self):
        kind = self.consume('keyword')[1]  # field или static
        var_type = self.consume()[1]

        while True:
            name = self.consume('identifier')[1]
            self.define(name, var_type, kind)

            if not self.check(','):
                break
            self.consume('symbol', ',')

        self.consume('symbol', ';')


    # ---------- подпрограммы ----------

    def compile_subroutine_dec(self):
        # переменные подпрограммы начинаем с чистого листа
        self.sub_symbols = {}
        self.arg_count = 0
        self.var_count = 0

        self.subroutine_kind = self.consume('keyword')[1]
        self.consume()  # тип возвращаемого значения
        name = self.consume('identifier')[1]

        if self.subroutine_kind == 'method':
            # объект передаётся скрытым аргументом номер 0
            self.define('this', self.class_name, 'arg')

        self.consume('symbol', '(')
        self.compile_parameter_list()
        self.consume('symbol', ')')

        self.consume('symbol', '{')

        while self.check('var'):
            self.compile_vars()

        # теперь известно, сколько локальных переменных
        self.emit(f'function {self.class_name}.{name} {self.var_count}')

        if self.subroutine_kind == 'constructor':
            # выделяем память под объект: по одному слову на каждое поле
            self.emit(f'push constant {self.field_count}')
            self.emit('call Memory.alloc 1')
            self.emit('pop pointer 0')
        elif self.subroutine_kind == 'method':
            # THIS = объект, который пришёл первым аргументом
            self.emit('push argument 0')
            self.emit('pop pointer 0')

        self.compile_statements()

        self.consume('symbol', '}')


    def compile_parameter_list(self):
        if self.check(')'):
            return

        while True:
            var_type = self.consume()[1]
            name = self.consume('identifier')[1]
            self.define(name, var_type, 'arg')

            if not self.check(','):
                break
            self.consume('symbol', ',')


    def compile_vars(self):
        self.consume('keyword', 'var')
        var_type = self.consume()[1]

        while True:
            name = self.consume('identifier')[1]
            self.define(name, var_type, 'var')

            if not self.check(','):
                break
            self.consume('symbol', ',')

        self.consume('symbol', ';')


    # ---------- операторы ----------

    def compile_statements(self):
        # работаем, пока видим начало оператора
        # закрывающую } забирает тот, кто открывал блок
        while self.check('let') or self.check('if') or self.check('while') or self.check('do') or self.check('return'):
            if self.check('let'):
                self.compile_let()
            elif self.check('if'):
                self.compile_if()
            elif self.check('while'):
                self.compile_while()
            elif self.check('do'):
                self.compile_do()
            else:
                self.compile_return()


    def compile_let(self):
        self.consume('keyword', 'let')
        name = self.consume('identifier')[1]

        if self.check('['):
            # let a[i] = выражение;
            self.consume('symbol', '[')
            self.push_var(name)          # адрес массива
            self.compile_expression()    # индекс
            self.consume('symbol', ']')
            self.emit('add')             # на стеке адрес элемента

            self.consume('symbol', '=')
            self.compile_expression()    # значение
            self.consume('symbol', ';')

            # значение прячем в temp 0: правая часть могла сама
            # читать массив и изменить THAT
            self.emit('pop temp 0')
            self.emit('pop pointer 1')
            self.emit('push temp 0')
            self.emit('pop that 0')
        else:
            # let x = выражение;
            self.consume('symbol', '=')
            self.compile_expression()
            self.consume('symbol', ';')
            self.pop_var(name)


    def compile_if(self):
        # номер берём сразу, до разбора тел, чтобы у вложенных if были другие номера
        n = self.label_count
        self.label_count += 1

        self.consume('keyword', 'if')
        self.consume('symbol', '(')
        self.compile_expression()
        self.consume('symbol', ')')

        self.emit(f'if-goto IF_TRUE{n}')
        self.emit(f'goto IF_FALSE{n}')
        self.emit(f'label IF_TRUE{n}')

        self.consume('symbol', '{')
        self.compile_statements()
        self.consume('symbol', '}')

        if self.check('else'):
            self.emit(f'goto IF_END{n}')
            self.emit(f'label IF_FALSE{n}')

            self.consume('keyword', 'else')
            self.consume('symbol', '{')
            self.compile_statements()
            self.consume('symbol', '}')

            self.emit(f'label IF_END{n}')
        else:
            self.emit(f'label IF_FALSE{n}')


    def compile_while(self):
        n = self.label_count
        self.label_count += 1

        self.consume('keyword', 'while')
        self.emit(f'label WHILE_EXP{n}')

        self.consume('symbol', '(')
        self.compile_expression()
        self.consume('symbol', ')')

        self.emit(f'if-goto WHILE_BODY{n}')
        self.emit(f'goto WHILE_END{n}')
        self.emit(f'label WHILE_BODY{n}')

        self.consume('symbol', '{')
        self.compile_statements()
        self.consume('symbol', '}')

        self.emit(f'goto WHILE_EXP{n}')
        self.emit(f'label WHILE_END{n}')


    def compile_do(self):
        self.consume('keyword', 'do')
        self.compile_subroutine_call()
        self.consume('symbol', ';')

        # результат вызова не нужен
        self.emit('pop temp 0')


    def compile_return(self):
        self.consume('keyword', 'return')

        if self.check(';'):
            self.emit('push constant 0')
        else:
            self.compile_expression()

        self.consume('symbol', ';')
        self.emit('return')


    # ---------- выражения ----------

    def compile_expression(self):
        self.compile_term()

        # приоритета у операций нет, считаем слева направо
        while self.current()[0] == 'symbol' and self.current()[1] in ['+', '-', '*', '/', '&', '|', '<', '>', '=']:
            operator = self.consume('symbol')[1]
            self.compile_term()
            self.emit_operation(operator)


    def emit_operation(self, operator):
        if operator == '+':
            self.emit('add')
        elif operator == '-':
            self.emit('sub')
        elif operator == '*':
            self.emit('call Math.multiply 2')
        elif operator == '/':
            self.emit('call Math.divide 2')
        elif operator == '&':
            self.emit('and')
        elif operator == '|':
            self.emit('or')
        elif operator == '<':
            self.emit('lt')
        elif operator == '>':
            self.emit('gt')
        elif operator == '=':
            self.emit('eq')


    def compile_term(self):
        token_type = self.current()[0]
        token_value = self.current()[1]

        if token_type == 'integerConstant':
            self.consume()
            self.emit(f'push constant {token_value}')

        elif token_type == 'stringConstant':
            self.compile_string()

        elif token_type == 'keyword':
            self.consume()
            if token_value == 'true':
                self.emit('push constant 0')
                self.emit('not')             # все биты единицы, то есть -1
            elif token_value == 'false' or token_value == 'null':
                self.emit('push constant 0')
            elif token_value == 'this':
                self.emit('push pointer 0')
            else:
                raise Exception("Unexpected keyword in expression: {}".format(token_value))

        elif token_type == 'symbol' and token_value == '(':
            self.consume('symbol', '(')
            self.compile_expression()
            self.consume('symbol', ')')

        elif token_type == 'symbol' and token_value == '-':
            self.consume('symbol', '-')
            self.compile_term()
            self.emit('neg')

        elif token_type == 'symbol' and token_value == '~':
            self.consume('symbol', '~')
            self.compile_term()
            self.emit('not')

        elif token_type == 'identifier':
            # смотрим на следующий токен, чтобы понять, что это
            next_value = self.peek()[1]

            if next_value == '[':
                self.compile_array_read()
            elif next_value == '(' or next_value == '.':
                self.compile_subroutine_call()
            else:
                self.consume('identifier')
                self.push_var(token_value)

        else:
            raise Exception("Unexpected token in expression: {} {} (token {})".format(token_type, token_value, self.pos))


    def compile_string(self):
        text = self.consume('stringConstant')[1]

        self.emit(f'push constant {len(text)}')
        self.emit('call String.new 1')

        # каждый символ добавляем в строку (appendChar возвращает ту же строку)
        for char in text:
            self.emit(f'push constant {ord(char)}')
            self.emit('call String.appendChar 2')


    def compile_array_read(self):
        # a[i]
        name = self.consume('identifier')[1]

        self.push_var(name)
        self.consume('symbol', '[')
        self.compile_expression()
        self.consume('symbol', ']')

        self.emit('add')
        self.emit('pop pointer 1')
        self.emit('push that 0')


    def compile_subroutine_call(self):
        name = self.consume('identifier')[1]
        arg_count = 0

        if self.check('.'):
            self.consume('symbol', '.')
            subroutine_name = self.consume('identifier')[1]

            symbol = self.find(name)
            if symbol is not None:
                # объект.метод(...): объект первым аргументом, класс берём из типа переменной
                self.push_var(name)
                full_name = f'{symbol[0]}.{subroutine_name}'
                arg_count = 1
            else:
                # Класс.функция(...) или Класс.new(...)
                full_name = f'{name}.{subroutine_name}'
        else:
            # метод(...) текущего класса: объект это this
            self.emit('push pointer 0')
            full_name = f'{self.class_name}.{name}'
            arg_count = 1

        self.consume('symbol', '(')
        arg_count += self.compile_expression_list()
        self.consume('symbol', ')')

        self.emit(f'call {full_name} {arg_count}')


    def compile_expression_list(self):
        count = 0

        if self.check(')'):
            return count

        while True:
            self.compile_expression()
            count += 1

            if not self.check(','):
                break
            self.consume('symbol', ',')

        return count


# ---------- работа с файлами ----------

def compile_file(jack_path):
    with open(jack_path, 'r') as f:
        jack_code = f.read()

    comp = compiler(jack_code)
    comp.compile()

    vm_path = os.path.splitext(jack_path)[0] + '.vm'
    with open(vm_path, 'w') as f:
        f.writelines(f'{line}\n' for line in comp.vm_code)

    print(f'{jack_path} -> {vm_path}')


def main():
    if len(sys.argv) < 2:
        # без аргументов: компилируем встроенные примеры и печатаем VM-код
        for jack_code in [JACK_CODE, JACK_CODE_2]:
            comp = compiler(jack_code)
            comp.compile()

            print(f'--- {comp.class_name} ---')
            for line in comp.vm_code:
                print(line)
        return

    path = sys.argv[1]

    if os.path.isdir(path):
        for file_name in sorted(os.listdir(path)):
            if file_name.endswith('.jack'):
                compile_file(os.path.join(path, file_name))
    else:
        compile_file(path)


if __name__ == '__main__':
    main()
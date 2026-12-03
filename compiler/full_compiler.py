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

        # токены: комментарии тоже ловим регуляркой, а потом выбрасываем,
        # чтобы // внутри строки в кавычках не считался комментарием
        raw_tokens = re.findall(
            r'//[^\n]*|/\*.*?\*/|"[^"\n]*"|[A-Za-z_]\w*|[0-9]+|[{}()\[\].,;+\-*/&|<>=~]',
            jack_code,
            re.DOTALL
        )
        self.tokens = [t for t in raw_tokens if not t.startswith('//') and not t.startswith('/*')]

        self.marked_tokens = []
        self.vm_code = []
        self.pos = 0

        self.class_name = ''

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

        # бинарные операции: символ -> команда VM
        self.operations = {
            '+': 'add',
            '-': 'sub',
            '*': 'call Math.multiply 2',
            '/': 'call Math.divide 2',
            '&': 'and',
            '|': 'or',
            '<': 'lt',
            '>': 'gt',
            '=': 'eq',
        }

        # вид переменной -> сегмент VM
        self.kind_to_segment = {
            'static': 'static',
            'field': 'this',
            'arg': 'argument',
            'var': 'local',
        }

        # таблицы символов: имя -> (тип, вид, номер)
        self.class_symbols = {}
        self.subroutine_symbols = {}
        self.counts = {'static': 0, 'field': 0, 'arg': 0, 'var': 0}

        self.current_subroutine_kind = None
        self.label_count = 0

        self.mark_tokens()


    def mark_tokens(self):
        for token in self.tokens:
            if token in self.keywords:
                self.marked_tokens.append(['keyword', token])
            elif token in self.symbols:
                self.marked_tokens.append(['symbol', token])
            elif token.startswith('"'):
                # значение строки хранится без кавычек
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
        # следующий токен после текущего
        if self.pos + 1 >= len(self.marked_tokens):
            return [None, None]
        return self.marked_tokens[self.pos + 1]


    def is_token(self, token_type, token_value):
        # проверка и типа, и значения: строка "let" не должна считаться ключевым словом
        current_token = self.current()
        return current_token[0] == token_type and current_token[1] == token_value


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
        table = self.class_symbols if kind in ['static', 'field'] else self.subroutine_symbols
        table[name] = (var_type, kind, self.counts[kind])
        self.counts[kind] += 1


    def lookup(self, name):
        # сначала область подпрограммы, потом область класса
        if name in self.subroutine_symbols:
            return self.subroutine_symbols[name]
        if name in self.class_symbols:
            return self.class_symbols[name]
        return None


    def lookup_or_fail(self, name):
        symbol = self.lookup(name)
        if symbol is None:
            raise Exception("Unknown variable: {}".format(name))
        if symbol[1] == 'field' and self.current_subroutine_kind == 'function':
            raise Exception("Field '{}' cannot be used inside a function".format(name))
        return symbol


    def push_var(self, name):
        var_type, kind, index = self.lookup_or_fail(name)
        self.emit(f'push {self.kind_to_segment[kind]} {index}')


    def pop_var(self, name):
        var_type, kind, index = self.lookup_or_fail(name)
        self.emit(f'pop {self.kind_to_segment[kind]} {index}')


    # ---------- точка входа ----------

    def compile(self):
        self.consume('keyword', 'class')
        self.class_name = self.consume('identifier')[1]

        self.consume('symbol', '{')

        while self.current()[0] == 'keyword' and self.current()[1] in ['field', 'static']:
            self.compile_class_var_dec()

        while self.current()[0] == 'keyword' and self.current()[1] in ['constructor', 'function', 'method']:
            self.compile_subroutine_dec()

        self.consume('symbol', '}')


    # ---------- объявления ----------

    def compile_class_var_dec(self):
        kind = self.consume('keyword')[1]  # field или static
        var_type = self.consume()[1]

        while True:
            name = self.consume('identifier')[1]
            self.define(name, var_type, kind)

            if not self.is_token('symbol', ','):
                break
            self.consume('symbol', ',')

        self.consume('symbol', ';')


    def compile_subroutine_dec(self):
        # область подпрограммы создаётся заново
        self.subroutine_symbols = {}
        self.counts['arg'] = 0
        self.counts['var'] = 0

        self.current_subroutine_kind = self.consume('keyword')[1]  # constructor, function, method
        self.consume()  # тип возвращаемого значения
        function_name = self.consume('identifier')[1]

        if self.current_subroutine_kind == 'method':
            # объект передаётся скрытым нулевым аргументом
            self.define('this', self.class_name, 'arg')

        self.consume('symbol', '(')
        self.compile_parameter_list()
        self.consume('symbol', ')')

        self.consume('symbol', '{')

        while self.is_token('keyword', 'var'):
            self.compile_vars()

        self.emit(f'function {self.class_name}.{function_name} {self.counts["var"]}')

        if self.current_subroutine_kind == 'constructor':
            # память под объект: по слову на каждое поле
            self.emit(f'push constant {self.counts["field"]}')
            self.emit('call Memory.alloc 1')
            self.emit('pop pointer 0')
        elif self.current_subroutine_kind == 'method':
            self.emit('push argument 0')
            self.emit('pop pointer 0')

        self.compile_statements()

        self.consume('symbol', '}')


    def compile_parameter_list(self):
        if self.is_token('symbol', ')'):
            return

        while True:
            var_type = self.consume()[1]
            name = self.consume('identifier')[1]
            self.define(name, var_type, 'arg')

            if not self.is_token('symbol', ','):
                break
            self.consume('symbol', ',')


    def compile_vars(self):
        self.consume('keyword', 'var')
        var_type = self.consume()[1]

        while True:
            name = self.consume('identifier')[1]
            self.define(name, var_type, 'var')

            if not self.is_token('symbol', ','):
                break
            self.consume('symbol', ',')

        self.consume('symbol', ';')


    # ---------- операторы ----------

    def compile_statements(self):
        # останавливаемся на первом токене, который не начало оператора
        # (обычно это '}'), закрывающую скобку забирает вызывающий
        while self.current()[0] == 'keyword' and self.current()[1] in ['let', 'if', 'while', 'do', 'return']:
            statement = self.current()[1]

            if statement == 'let':
                self.compile_let()
            elif statement == 'if':
                self.compile_if()
            elif statement == 'while':
                self.compile_while()
            elif statement == 'do':
                self.compile_do()
            elif statement == 'return':
                self.compile_return()


    def compile_let(self):
        self.consume('keyword', 'let')
        name = self.consume('identifier')[1]

        if self.is_token('symbol', '['):
            # let a[i] = выражение;
            self.consume('symbol', '[')
            self.push_var(name)           # адрес массива
            self.compile_expression()     # индекс
            self.consume('symbol', ']')
            self.emit('add')              # адрес элемента лежит на стеке

            self.consume('symbol', '=')
            self.compile_expression()     # значение
            self.consume('symbol', ';')

            # значение прячем в temp 0, потому что правая часть
            # могла сама использовать THAT
            self.emit('pop temp 0')
            self.emit('pop pointer 1')
            self.emit('push temp 0')
            self.emit('pop that 0')
        else:
            self.consume('symbol', '=')
            self.compile_expression()
            self.consume('symbol', ';')
            self.pop_var(name)


    def compile_if(self):
        # номер берём сразу, до разбора тел: так вложенные if получат другие номера
        label_id = self.label_count
        self.label_count += 1

        self.consume('keyword', 'if')
        self.consume('symbol', '(')
        self.compile_expression()
        self.consume('symbol', ')')

        self.emit(f'if-goto IF_TRUE{label_id}')
        self.emit(f'goto IF_FALSE{label_id}')
        self.emit(f'label IF_TRUE{label_id}')

        self.consume('symbol', '{')
        self.compile_statements()
        self.consume('symbol', '}')

        if self.is_token('keyword', 'else'):
            self.emit(f'goto IF_END{label_id}')
            self.emit(f'label IF_FALSE{label_id}')

            self.consume('keyword', 'else')
            self.consume('symbol', '{')
            self.compile_statements()
            self.consume('symbol', '}')

            self.emit(f'label IF_END{label_id}')
        else:
            # без else метка FALSE и есть конец
            self.emit(f'label IF_FALSE{label_id}')


    def compile_while(self):
        label_id = self.label_count
        self.label_count += 1

        self.consume('keyword', 'while')
        self.emit(f'label WHILE_EXP{label_id}')

        self.consume('symbol', '(')
        self.compile_expression()
        self.consume('symbol', ')')

        self.emit(f'if-goto WHILE_BODY{label_id}')
        self.emit(f'goto WHILE_END{label_id}')
        self.emit(f'label WHILE_BODY{label_id}')

        self.consume('symbol', '{')
        self.compile_statements()
        self.consume('symbol', '}')

        self.emit(f'goto WHILE_EXP{label_id}')
        self.emit(f'label WHILE_END{label_id}')


    def compile_do(self):
        self.consume('keyword', 'do')
        self.compile_subroutine_call()
        self.consume('symbol', ';')
        self.emit('pop temp 0')  # результат вызова выбрасываем


    def compile_return(self):
        self.consume('keyword', 'return')

        if self.is_token('symbol', ';'):
            self.emit('push constant 0')
        else:
            self.compile_expression()

        self.consume('symbol', ';')
        self.emit('return')


    # ---------- выражения ----------

    def compile_expression(self):
        self.compile_term()

        # приоритета у операций нет, считаем слева направо
        while self.current()[0] == 'symbol' and self.current()[1] in self.operations:
            operator = self.consume('symbol')[1]
            self.compile_term()
            self.emit(self.operations[operator])


    def compile_term(self):
        token_type, token_value = self.current()

        if token_type == 'integerConstant':
            self.consume()
            self.emit(f'push constant {token_value}')

        elif token_type == 'stringConstant':
            self.consume()
            self.emit(f'push constant {len(token_value)}')
            self.emit('call String.new 1')
            for char in token_value:
                self.emit(f'push constant {ord(char)}')
                self.emit('call String.appendChar 2')

        elif token_type == 'keyword':
            self.consume()
            if token_value == 'true':
                self.emit('push constant 0')
                self.emit('not')
            elif token_value in ['false', 'null']:
                self.emit('push constant 0')
            elif token_value == 'this':
                self.emit('push pointer 0')
            else:
                raise Exception("Unexpected keyword in expression: {}".format(token_value))

        elif token_type == 'symbol' and token_value == '(':
            self.consume('symbol', '(')
            self.compile_expression()
            self.consume('symbol', ')')

        elif token_type == 'symbol' and token_value in ['-', '~']:
            self.consume()
            self.compile_term()
            self.emit('neg' if token_value == '-' else 'not')

        elif token_type == 'identifier':
            next_value = self.peek()[1]

            if next_value == '[':
                # чтение элемента массива
                self.consume('identifier')
                self.push_var(token_value)
                self.consume('symbol', '[')
                self.compile_expression()
                self.consume('symbol', ']')
                self.emit('add')
                self.emit('pop pointer 1')
                self.emit('push that 0')
            elif next_value in ['(', '.']:
                self.compile_subroutine_call()
            else:
                self.consume('identifier')
                self.push_var(token_value)

        else:
            raise Exception("Unexpected token in expression: {} {} (token {})".format(token_type, token_value, self.pos))


    def compile_subroutine_call(self):
        name = self.consume('identifier')[1]
        arg_count = 0

        if self.is_token('symbol', '.'):
            self.consume('symbol', '.')
            subroutine_name = self.consume('identifier')[1]

            symbol = self.lookup(name)
            if symbol is not None:
                # объект.метод(...): объект идёт первым аргументом
                self.push_var(name)
                full_name = f'{symbol[0]}.{subroutine_name}'
                arg_count = 1
            else:
                # Класс.функция(...) или Класс.конструктор(...)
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

        if self.is_token('symbol', ')'):
            return count

        while True:
            self.compile_expression()
            count += 1

            if not self.is_token('symbol', ','):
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
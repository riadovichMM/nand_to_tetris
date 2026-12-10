import re
import sys


# ======================================================================
# МИНИ-КОМПИЛЯТОР JACK -> VM  (учебный)
#
# Как он устроен, в трёх шагах:
#
#   1. РАЗБИВАЕМ код на токены (слова и символы).
#   2. ЧИТАЕМ токены слева направо методом "рекурсивного спуска":
#      на каждое правило языка (класс, функция, let, if, выражение...)
#      есть свой метод compile_..., и методы вызывают друг друга.
#   3. Читая код, ТУТ ЖЕ выдаём VM-команды через self.emit(...).
#      Отдельного дерева разбора нет: прочитали конструкцию, сразу
#      записали для неё VM-код.
#
# Что умеет: class, static/field, constructor/method/function,
#            var, let, if/else, while, do, return, выражения, вызовы.
# Чего нет (это упражнения для тебя): строки и массивы.
#
# Запуск без аргументов: компилирует пример JACK_CODE и печатает VM-код.
# Запуск с файлом:       python mini_compiler.py Файл.jack
# ======================================================================

# Показывать в VM-коде комментарии с исходной строкой Jack?
SHOW_SOURCE_COMMENTS = True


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


# Бинарные операции Jack -> команда VM.
# У операций в Jack нет приоритета: всё считается слева направо.
# Умножения и деления в VM нет, их делает операционная система.
OPERATIONS = {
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


class compiler:

    def __init__(self, source):
        # --- шаг 1: токены ---
        # Регулярка находит: комментарии, строки, слова, числа, символы.
        # Комментарии находим, чтобы потом выбросить (так // внутри строки
        # в кавычках не принимается за комментарий).
        tokens = re.findall(
            r'//[^\n]*|/\*.*?\*/|"[^"\n]*"|[A-Za-z_]\w*|[0-9]+|[{}()\[\].,;+\-*/&|<>=~]',
            source,
            re.DOTALL
        )
        self.tokens = [t for t in tokens if not t.startswith('//') and not t.startswith('/*')]
        self.pos = 0        # какой токен читаем сейчас
        self.vm = []        # сюда складываем VM-команды

        self.class_name = ''
        self.current_function_kind = None   # constructor, function или method

        # --- таблица символов: имя -> номер в своём виде ---
        # Номер = порядковый номер переменной внутри её вида, с нуля.
        self.static_vars = {}       # живут весь класс
        self.static_count = 0

        self.field_vars = {}        # живут весь класс
        self.field_count = 0

        self.argument_vars = {}     # живут одну подпрограмму
        self.argument_count = 0

        self.local_vars = {}        # живут одну подпрограмму (var)
        self.local_count = 0

        # Типы переменных нужны только для вызова объект.метод():
        # по типу переменной узнаём, в каком классе искать метод.
        self.class_types = {}       # static и field
        self.sub_types = {}         # argument и local

        self.label_count = 0        # чтобы метки if и while не повторялись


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


    def add_comment(self, vm_index, start_pos):
        # Вставить в VM-код комментарий с исходным текстом Jack
        # перед командами, которые мы для него выдали.
        if SHOW_SOURCE_COMMENTS:
            text = ' '.join(self.tokens[start_pos:self.pos])
            self.vm.insert(vm_index, '// ' + text)


    # ------------------------------------------------------------------
    # Класс и подпрограммы
    # ------------------------------------------------------------------

    def compile_class(self):
        # class Имя { объявления переменных   подпрограммы }
        self.consume('class')
        self.class_name = self.consume()
        self.consume('{')

        while self.current() in ('field', 'static'):
            self.compile_class_var_dec()

        while self.current() in ('constructor', 'function', 'method'):
            self.compile_function()

        self.consume('}')


    def compile_class_var_dec(self):
        # field int x, y;   или   static int count;
        # Кода не порождает, только заполняет таблицу символов.
        var_kind = self.consume()       # field или static
        var_type = self.consume()

        while True:
            name = self.consume()

            if var_kind == 'field':
                self.field_vars[name] = self.field_count
                self.field_count += 1
            else:
                self.static_vars[name] = self.static_count
                self.static_count += 1

            self.class_types[name] = var_type

            if self.current() != ',':
                break
            self.consume(',')

        self.consume(';')


    def compile_function(self):
        # constructor/function/method Тип имя(параметры) { var...  операторы }

        # Переменные подпрограммы начинаем с чистого листа.
        self.local_vars = {}
        self.local_count = 0
        self.argument_vars = {}
        self.argument_count = 0
        self.sub_types = {}

        function_kind = self.consume()
        self.current_function_kind = function_kind
        return_type = self.consume()
        function_name = self.consume()

        if function_kind == 'method':
            # Объект приходит скрытым аргументом номер 0,
            # поэтому настоящие параметры метода начинаются с номера 1.
            self.argument_count = 1

        self.consume('(')
        self.compile_parameters()
        self.consume(')')
        self.consume('{')

        while self.current() == 'var':
            self.compile_var()

        # Только теперь известно, сколько локальных переменных.
        self.emit(f'function {self.class_name}.{function_name} {self.local_count}')

        if function_kind == 'constructor':
            # Объекта ещё нет: просим у ОС память под все поля
            # и записываем её адрес в THIS (pointer 0).
            self.emit(f'push constant {self.field_count}')
            self.emit('call Memory.alloc 1')
            self.emit('pop pointer 0')
        elif function_kind == 'method':
            # Объект уже есть, он пришёл первым аргументом.
            # Записываем его в THIS, чтобы работал сегмент this.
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
            self.sub_types[name] = param_type

            if self.current() != ',':
                break
            self.consume(',')


    def compile_var(self):
        # var int i, j;   Кода не порождает, заполняет таблицу.
        self.consume('var')
        var_type = self.consume()

        while True:
            name = self.consume()

            self.local_vars[name] = self.local_count
            self.local_count += 1
            self.sub_types[name] = var_type

            if self.current() != ',':
                break
            self.consume(',')

        self.consume(';')


    # ------------------------------------------------------------------
    # Операторы
    # ------------------------------------------------------------------

    def compile_statements(self):
        # Читаем операторы, пока они идут подряд.
        # Закрывающую } заберёт тот, кто открыл блок.
        while self.current() in ('let', 'if', 'while', 'do', 'return'):
            if self.current() == 'let':
                self.compile_let()
            elif self.current() == 'if':
                self.compile_if()
            elif self.current() == 'while':
                self.compile_while()
            elif self.current() == 'do':
                self.compile_do()
            else:
                self.compile_return()


    def compile_let(self):
        # let x = выражение;
        # Сначала считаем правую часть (результат окажется на стеке),
        # потом pop в переменную.
        start_pos = self.pos
        vm_index = len(self.vm)

        self.consume('let')
        name = self.consume()

        if self.current() == '[':
            raise SyntaxError('Массивы в мини-компиляторе не реализованы (упражнение)')

        self.consume('=')
        self.compile_expression()
        self.consume(';')

        # Куда сохранить результат? Ищем имя: сначала переменные
        # подпрограммы, потом переменные класса.
        if name in self.local_vars:
            self.emit(f'pop local {self.local_vars[name]}')
        elif name in self.argument_vars:
            self.emit(f'pop argument {self.argument_vars[name]}')
        elif name in self.field_vars:
            if self.current_function_kind == 'function':
                raise SyntaxError(f'Поле {name} нельзя использовать внутри function')
            self.emit(f'pop this {self.field_vars[name]}')     # поля лежат в сегменте this
        elif name in self.static_vars:
            self.emit(f'pop static {self.static_vars[name]}')
        else:
            raise SyntaxError(f'Неизвестная переменная: {name}')

        self.add_comment(vm_index, start_pos)


    def compile_if(self):
        # if (условие) { A } else { B }
        #
        #   <условие>
        #   if-goto IF_TRUE   // условие истинно -> ветка A
        #   goto IF_FALSE     // иначе -> ветка B
        #   label IF_TRUE
        #   A
        #   goto IF_END       // после A перепрыгиваем B
        #   label IF_FALSE
        #   B
        #   label IF_END
        start_pos = self.pos
        vm_index = len(self.vm)

        # Номер метки берём СРАЗУ, до разбора тел: так у вложенных
        # if будут другие номера, и метки не перепутаются.
        n = self.label_count
        self.label_count += 1

        self.consume('if')
        self.consume('(')
        self.compile_expression()
        self.consume(')')
        self.add_comment(vm_index, start_pos)

        self.emit(f'if-goto IF_TRUE{n}')
        self.emit(f'goto IF_FALSE{n}')
        self.emit(f'label IF_TRUE{n}')

        self.consume('{')
        self.compile_statements()
        self.consume('}')

        if self.current() == 'else':
            self.emit(f'goto IF_END{n}')
            self.emit(f'label IF_FALSE{n}')

            self.consume('else')
            self.consume('{')
            self.compile_statements()
            self.consume('}')

            self.emit(f'label IF_END{n}')
        else:
            # Без else метка FALSE и есть конец if.
            self.emit(f'label IF_FALSE{n}')


    def compile_while(self):
        # while (условие) { тело }
        #
        #   label WHILE_EXP     // сюда возвращаемся проверять условие
        #   <условие>
        #   if-goto WHILE_BODY  // истинно -> идём в тело
        #   goto WHILE_END      // ложно -> выходим
        #   label WHILE_BODY
        #   тело
        #   goto WHILE_EXP
        #   label WHILE_END
        start_pos = self.pos
        vm_index = len(self.vm)

        n = self.label_count
        self.label_count += 1

        self.consume('while')
        self.emit(f'label WHILE_EXP{n}')

        self.consume('(')
        self.compile_expression()
        self.consume(')')
        self.add_comment(vm_index, start_pos)

        self.emit(f'if-goto WHILE_BODY{n}')
        self.emit(f'goto WHILE_END{n}')
        self.emit(f'label WHILE_BODY{n}')

        self.consume('{')
        self.compile_statements()
        self.consume('}')

        self.emit(f'goto WHILE_EXP{n}')
        self.emit(f'label WHILE_END{n}')


    def compile_do(self):
        # do вызов;
        # Любая подпрограмма кладёт на стек результат,
        # а do он не нужен, поэтому его выбрасываем.
        start_pos = self.pos
        vm_index = len(self.vm)

        self.consume('do')
        self.compile_call()
        self.consume(';')

        self.emit('pop temp 0')
        self.add_comment(vm_index, start_pos)


    def compile_return(self):
        # return выражение;   или   return;
        # В VM каждая подпрограмма обязана оставить на стеке значение,
        # поэтому у void возвращаем 0.
        start_pos = self.pos
        vm_index = len(self.vm)

        self.consume('return')

        if self.current() == ';':
            self.emit('push constant 0')
        else:
            self.compile_expression()

        self.consume(';')

        self.emit('return')
        self.add_comment(vm_index, start_pos)


    # ------------------------------------------------------------------
    # Выражения
    # ------------------------------------------------------------------

    def compile_expression(self):
        # term (операция term)*
        # Постфиксная запись: левый операнд, правый операнд, потом операция.
        # Для 2 + 3 получится: push 2, push 3, add.
        self.compile_term()

        while self.current() in OPERATIONS:
            operator = self.consume()
            self.compile_term()
            self.emit(OPERATIONS[operator])


    def compile_term(self):
        # Самое маленькое выражение: число, переменная, вызов, скобки...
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
            self.emit('push constant 0', 'not')     # not 0 = все биты единицы = -1

        elif token == 'false' or token == 'null':
            self.consume()
            self.emit('push constant 0')

        elif token == 'this':
            self.consume()
            self.emit('push pointer 0')             # адрес текущего объекта

        elif token == '(':
            # Скобки кода не порождают, они только задают порядок разбора.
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
            # Имя. Что это, понимаем по следующему токену:
            #   имя(...)  или  имя.метод(...)  -> вызов
            #   имя[...]                       -> массив
            #   иначе                          -> просто переменная
            next_token = self.peek()

            if next_token == '[':
                raise SyntaxError('Массивы в мини-компиляторе не реализованы (упражнение)')
            elif next_token == '(' or next_token == '.':
                self.compile_call()
            else:
                self.consume()

                # Обычная переменная: кладём её значение на стек.
                if token in self.local_vars:
                    self.emit(f'push local {self.local_vars[token]}')
                elif token in self.argument_vars:
                    self.emit(f'push argument {self.argument_vars[token]}')
                elif token in self.field_vars:
                    if self.current_function_kind == 'function':
                        raise SyntaxError(f'Поле {token} нельзя использовать внутри function')
                    self.emit(f'push this {self.field_vars[token]}')
                elif token in self.static_vars:
                    self.emit(f'push static {self.static_vars[token]}')
                else:
                    raise SyntaxError(f'Неизвестная переменная: {token}')

        else:
            raise SyntaxError(f'Неожиданный токен в выражении: {token}')


    def compile_call(self):
        # Три вида вызовов:
        #
        #   метод(...)           метод этого же класса: объект = this
        #   переменная.метод()   метод объекта: объект кладём первым аргументом
        #   Класс.функция(...)   функция или конструктор: объекта нет
        #
        # Для метода в call число аргументов на 1 больше (объект тоже аргумент).
        name = self.consume()
        arg_count = 0

        if self.current() == '.':
            self.consume('.')
            subroutine = self.consume()

            # name это переменная? Тогда кладём объект на стек первым аргументом,
            # а класс берём из типа переменной.
            if name in self.local_vars:
                self.emit(f'push local {self.local_vars[name]}')
                full_name = f'{self.sub_types[name]}.{subroutine}'
                arg_count = 1
            elif name in self.argument_vars:
                self.emit(f'push argument {self.argument_vars[name]}')
                full_name = f'{self.sub_types[name]}.{subroutine}'
                arg_count = 1
            elif name in self.field_vars:
                if self.current_function_kind == 'function':
                    raise SyntaxError(f'Поле {name} нельзя использовать внутри function')
                self.emit(f'push this {self.field_vars[name]}')
                full_name = f'{self.class_types[name]}.{subroutine}'
                arg_count = 1
            elif name in self.static_vars:
                self.emit(f'push static {self.static_vars[name]}')
                full_name = f'{self.class_types[name]}.{subroutine}'
                arg_count = 1
            else:
                # Такой переменной нет, значит name это имя класса
                full_name = f'{name}.{subroutine}'
        else:
            self.emit('push pointer 0')
            full_name = f'{self.class_name}.{name}'
            arg_count = 1

        self.consume('(')
        arg_count += self.compile_expression_list()
        self.consume(')')

        self.emit(f'call {full_name} {arg_count}')


    def compile_expression_list(self):
        # (выражение, выражение, ...)  Возвращает, сколько их было.
        count = 0

        if self.current() == ')':
            return count

        while True:
            self.compile_expression()
            count += 1

            if self.current() != ',':
                break
            self.consume(',')

        return count


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1], 'r') as f:
            source = f.read()
    else:
        source = JACK_CODE

    comp = compiler(source)
    comp.compile_class()

    for line in comp.vm:
        print(line)


if __name__ == '__main__':
    main()
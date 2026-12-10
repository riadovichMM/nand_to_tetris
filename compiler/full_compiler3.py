import re
import sys


# ======================================================================
# МИНИ-КОМПИЛЯТОР JACK -> VM  (версия "для самых начинающих")
#
# ЗАЧЕМ ОН НУЖЕН
#   Ты пишешь программу на языке Jack (похож на Java/Си).
#   Процессор (и VM) такой язык не понимает: он знает только простые
#   команды вроде "положи число на стек" и "сложи два верхних числа".
#   Компилятор переводит программу с Jack на язык этих простых команд.
#
# ПРО СТЕК (без него ничего не понятно)
#   Стек это стопка чисел. Класть можно только сверху, брать только сверху.
#   Команда  push constant 7  кладёт число 7 на вершину стопки.
#   Команда  add              берёт два верхних числа, складывает
#                             и кладёт сумму обратно.
#   Пример: Jack-выражение  2 + 3  превращается в
#       push constant 2     // стопка: 2
#       push constant 3     // стопка: 2 3
#       add                 // стопка: 5
#
# ПРО СЕГМЕНТЫ (где хранятся переменные)
#   В VM у каждой переменной есть "адрес" из двух частей:
#   сегмент и номер. Например  local 0  это первая локальная переменная.
#     local     переменные, объявленные через var внутри функции
#     argument  параметры функции
#     this      поля объекта (field)
#     static    статические переменные класса
#   Команда  push local 0  кладёт значение переменной на стек.
#   Команда  pop local 0   снимает число со стека и записывает в переменную.
#
# КАК РАБОТАЕТ КОМПИЛЯТОР (3 шага)
#   1. ТОКЕНЫ. Разрезаем текст программы на кусочки: слова и символы.
#      "let x = 5;"  ->  ["let", "x", "=", "5", ";"]
#   2. ЧТЕНИЕ. Идём по кусочкам слева направо. Для каждой конструкции
#      языка (класс, функция, let, if, while...) есть свой метод
#      compile_...  Методы вызывают друг друга: compile_class вызывает
#      compile_function, та вызывает compile_statements, и так далее.
#      Это называется "рекурсивный спуск".
#   3. ВЫВОД. Как только прочитали конструкцию, сразу записываем для неё
#      VM-команды (метод emit). Отдельной структуры в памяти не строим.
#
# ЧТО УМЕЕТ: class, static/field, constructor/method/function,
#            var, let, if/else, while, do, return, выражения, вызовы.
# ЧЕГО НЕТ (упражнения для тебя): строки и массивы.
#
# ЗАПУСК
#   python mini_compiler_simple.py             компилирует пример JACK_CODE
#   python mini_compiler_simple.py Файл.jack   компилирует твой файл
# ======================================================================


# Если True, перед VM-командами каждой строки Jack печатается
# комментарий с этой строкой. Так видно, какой код откуда взялся.
SHOW_SOURCE_COMMENTS = True


# Пример программы на Jack, которая компилируется, если файл не указан.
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


# Бинарные операции: знак в Jack -> что писать в VM.
# В Jack у операций НЕТ приоритета: 2 + 3 * 4 считается слева направо,
# то есть (2 + 3) * 4. Хочешь другой порядок: ставь скобки.
# Умножения и деления в VM нет, их делает операционная система
# (функции Math.multiply и Math.divide), поэтому там стоит call.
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
        # source это весь текст программы на Jack одной строкой.

        # ---------- ШАГ 1: режем текст на токены ----------
        # re.findall находит все кусочки, подходящие под шаблон.
        # Шаблон состоит из вариантов через "|" (читается слева направо):
        #   //[^\n]*            комментарий до конца строки
        #   /\*.*?\*/           комментарий /* ... */
        #   "[^"\n]*"           строка в кавычках
        #   [A-Za-z_]\w*        слово (имя или ключевое слово)
        #   [0-9]+              число
        #   [{}()...]           одиночный символ: скобка, знак и т.п.
        # Пробелы и переводы строк не подходят ни под один вариант,
        # поэтому они просто пропадают.
        tokens = re.findall(
            r'//[^\n]*|/\*.*?\*/|"[^"\n]*"|[A-Za-z_]\w*|[0-9]+|[{}()\[\].,;+\-*/&|<>=~]',
            source,
            re.DOTALL
        )

        # Комментарии нашли только для того, чтобы выбросить.
        # (Так "//" внутри строки в кавычках не примут за комментарий.)
        self.tokens = []
        for token in tokens:
            if token.startswith('//') or token.startswith('/*'):
                continue
            self.tokens.append(token)

        self.pos = 0        # номер токена, который читаем сейчас
        self.vm = []        # сюда складываем готовые VM-команды (строки)

        self.class_name = ''                # имя класса, который компилируем
        self.current_function_kind = None   # constructor, function или method

        # ---------- ТАБЛИЦА СИМВОЛОВ ----------
        # Когда в коде встретится имя "value", надо знать: что это
        # и под каким номером лежит? Поэтому каждое объявление
        # записываем в словарь:  имя -> номер.
        #
        # Номер это порядковый номер переменной ВНУТРИ СВОЕГО ВИДА,
        # считая с нуля. Первое поле получит 0, второе 1, и т.д.
        # Первая локальная переменная тоже получит 0: у каждого вида
        # своя нумерация.
        #
        # Для каждого вида два значения: словарь и счётчик.
        # Счётчик показывает, сколько переменных этого вида уже
        # объявлено; он же даёт номер для следующей.

        self.static_vars = {}       # static: живут, пока компилируется весь класс
        self.static_count = 0

        self.field_vars = {}        # field: живут, пока компилируется весь класс
        self.field_count = 0

        self.argument_vars = {}     # параметры: живут одну подпрограмму
        self.argument_count = 0

        self.local_vars = {}        # var: живут одну подпрограмму
        self.local_count = 0

        # Типы переменных. Они нужны только для вызова  объект.метод():
        # по типу переменной мы узнаём, в каком классе искать метод.
        # (Если c имеет тип Counter, то c.add(3) это вызов Counter.add.)
        self.class_types = {}       # типы static и field
        self.sub_types = {}         # типы argument и local

        # Нужен, чтобы метки if и while имели разные имена:
        # IF_TRUE0, IF_TRUE1, WHILE_EXP2 и т.д.
        self.label_count = 0


    # ------------------------------------------------------------------
    # РАБОТА С ТОКЕНАМИ
    # Представь, что токены лежат в ряд, а self.pos это палец,
    # который показывает на текущий.
    # ------------------------------------------------------------------

    def current(self):
        # Какой токен под пальцем? (None, если токены кончились)
        if self.pos >= len(self.tokens):
            return None
        return self.tokens[self.pos]


    def peek(self):
        # Подглядеть на токен ПОСЛЕ текущего, палец не двигаем.
        # Нужно, чтобы отличить  x  от  x[...],  x(...)  и  x.y(...)
        if self.pos + 1 >= len(self.tokens):
            return None
        return self.tokens[self.pos + 1]


    def consume(self, expected=None):
        # Прочитать токен под пальцем и сдвинуть палец вправо.
        # Если мы ждали конкретный токен (например ';'), а там другой,
        # значит в программе ошибка, и мы останавливаемся с сообщением.
        token = self.current()

        if token is None:
            raise SyntaxError('Неожиданный конец кода')

        if expected is not None and token != expected:
            raise SyntaxError(f'Ожидалось {expected}, получено {token}')

        self.pos += 1
        return token


    def emit(self, *commands):
        # Записать одну или несколько VM-команд в результат.
        self.vm.extend(commands)


    def add_comment(self, vm_index, start_pos):
        # Вставляет в VM-код комментарий с исходным текстом Jack.
        #
        # Как это работает: перед тем как компилировать строку, мы
        # запоминаем два числа:
        #   start_pos  с какого токена строка началась
        #   vm_index   сколько VM-команд было до неё
        # Когда строка скомпилирована, берём её токены, склеиваем в текст
        # и вставляем перед командами, которые она породила.
        if SHOW_SOURCE_COMMENTS:
            text = ' '.join(self.tokens[start_pos:self.pos])
            self.vm.insert(vm_index, '// ' + text)


    # ------------------------------------------------------------------
    # КЛАСС И ПОДПРОГРАММЫ
    # ------------------------------------------------------------------

    def compile_class(self):
        # Вся программа это один класс:
        #
        #   class Имя {
        #       объявления field/static
        #       подпрограммы (constructor/function/method)
        #   }
        self.consume('class')
        self.class_name = self.consume()
        self.consume('{')

        # Сначала идут переменные класса...
        while self.current() in ('field', 'static'):
            self.compile_class_var_dec()

        # ...потом подпрограммы.
        while self.current() in ('constructor', 'function', 'method'):
            self.compile_function()

        self.consume('}')


    def compile_class_var_dec(self):
        # Пример:  field int x, y;    или    static int count;
        # VM-кода не порождает, только записывает переменные в таблицу.
        var_kind = self.consume()       # слово field или static
        var_type = self.consume()       # int, boolean, имя класса...

        # Через запятую может быть несколько имён, поэтому цикл.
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
        # Пример:
        #   method int max(int other) {
        #       var int i;
        #       ...операторы...
        #   }
        #
        # constructor  создаёт новый объект
        # method       работает с объектом (видит его поля)
        # function     обычная функция, объекта нет

        # Новая подпрограмма: забываем переменные прошлой.
        self.local_vars = {}
        self.local_count = 0
        self.argument_vars = {}
        self.argument_count = 0
        self.sub_types = {}

        function_kind = self.consume()
        self.current_function_kind = function_kind
        return_type = self.consume()        # тип результата (нам не нужен)
        function_name = self.consume()

        if function_kind == 'method':
            # Хитрость VM: метод получает объект скрытым первым
            # аргументом (argument 0). Поэтому настоящие параметры
            # метода нумеруются с единицы.
            self.argument_count = 1

        self.consume('(')
        self.compile_parameters()
        self.consume(')')
        self.consume('{')

        # Объявления var идут в самом начале тела подпрограммы.
        while self.current() == 'var':
            self.compile_var()

        # Заголовок VM-функции должен содержать число локальных
        # переменных. Мы узнали его только сейчас, дочитав все var.
        self.emit(f'function {self.class_name}.{function_name} {self.local_count}')

        if function_kind == 'constructor':
            # Объекта ещё нет. Просим операционную систему выделить
            # память (по одной ячейке на каждое поле). Она вернёт адрес,
            # и мы записываем его в pointer 0 (он же THIS).
            # После этого сегмент this указывает на наш новый объект.
            self.emit(f'push constant {self.field_count}')
            self.emit('call Memory.alloc 1')
            self.emit('pop pointer 0')
        elif function_kind == 'method':
            # Объект пришёл первым аргументом. Записываем его адрес
            # в pointer 0, чтобы сегмент this заработал.
            self.emit('push argument 0')
            self.emit('pop pointer 0')

        self.compile_statements()

        self.consume('}')


    def compile_parameters(self):
        # Пример:  (int a, int b)
        # VM-кода не порождает, записывает параметры в таблицу.
        if self.current() == ')':
            return      # параметров нет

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
        # Пример:  var int i, j;
        # VM-кода не порождает, записывает переменные в таблицу.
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
    # ОПЕРАТОРЫ (let, if, while, do, return)
    # ------------------------------------------------------------------

    def compile_statements(self):
        # Читаем операторы подряд, пока они не кончатся.
        # Закрывающую скобку } не трогаем: её заберёт тот,
        # кто открыл блок.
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
        # Пример:  let x = a + 1;
        #
        # Сначала вычисляем правую часть: её результат окажется на стеке.
        # Потом снимаем его со стека в переменную (pop).
        #
        #   let x = a + 1;   даёт:
        #       push local 1        // a
        #       push constant 1
        #       add                 // a + 1 лежит на стеке
        #       pop local 0         // записали в x
        start_pos = self.pos
        vm_index = len(self.vm)

        self.consume('let')
        name = self.consume()

        if self.current() == '[':
            raise SyntaxError('Массивы в мини-компиляторе не реализованы (упражнение)')

        self.consume('=')
        self.compile_expression()
        self.consume(';')

        # Теперь ищем, где живёт переменная name.
        # Порядок проверок важен: сначала переменные подпрограммы
        # (local, argument), потом переменные класса (field, static).
        # Поэтому локальная переменная "перекрывает" поле с тем же именем.
        if name in self.local_vars:
            self.emit(f'pop local {self.local_vars[name]}')
        elif name in self.argument_vars:
            self.emit(f'pop argument {self.argument_vars[name]}')
        elif name in self.field_vars:
            # Поля живут внутри объекта, а у function объекта нет.
            if self.current_function_kind == 'function':
                raise SyntaxError(f'Поле {name} нельзя использовать внутри function')
            self.emit(f'pop this {self.field_vars[name]}')     # поля лежат в сегменте this
        elif name in self.static_vars:
            self.emit(f'pop static {self.static_vars[name]}')
        else:
            raise SyntaxError(f'Неизвестная переменная: {name}')

        self.add_comment(vm_index, start_pos)


    def compile_if(self):
        # Пример:  if (условие) { A } else { B }
        #
        # В VM нет слова "if". Есть только метки (label) и переходы:
        #   goto метка      безусловно прыгнуть на метку
        #   if-goto метка   снять число со стека; если оно НЕ ноль
        #                   (то есть условие истинно), прыгнуть на метку
        #
        # Получается так:
        #
        #   <условие>
        #   if-goto IF_TRUE     // истина -> идём в ветку A
        #   goto IF_FALSE       // ложь   -> идём в ветку B
        #   label IF_TRUE
        #   A
        #   goto IF_END         // после A перепрыгиваем B
        #   label IF_FALSE
        #   B
        #   label IF_END
        start_pos = self.pos
        vm_index = len(self.vm)

        # Номер для меток берём СРАЗУ, до разбора тел. Тогда у вложенных
        # if номера будут другие и метки не перепутаются.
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
            # Без else метка IF_FALSE сама и есть конец if.
            self.emit(f'label IF_FALSE{n}')


    def compile_while(self):
        # Пример:  while (условие) { тело }
        #
        # Цикл это возврат назад по метке:
        #
        #   label WHILE_EXP     // сюда возвращаемся проверять условие
        #   <условие>
        #   if-goto WHILE_BODY  // истина -> идём в тело
        #   goto WHILE_END      // ложь   -> выходим из цикла
        #   label WHILE_BODY
        #   тело
        #   goto WHILE_EXP      // назад, проверять условие снова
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
        # Пример:  do Output.printInt(5);
        #
        # do вызывает подпрограмму и игнорирует результат.
        # Но в VM любая подпрограмма ОБЯЗАТЕЛЬНО кладёт результат на стек.
        # Если его не убрать, на стеке накопится мусор.
        # Поэтому после вызова выбрасываем его в temp 0 (временная ячейка).
        start_pos = self.pos
        vm_index = len(self.vm)

        self.consume('do')
        self.compile_call()
        self.consume(';')

        self.emit('pop temp 0')
        self.add_comment(vm_index, start_pos)


    def compile_return(self):
        # Пример:  return x + 1;    или    return;
        #
        # В VM каждая подпрограмма обязана оставить на стеке результат.
        # У void-подпрограмм результата нет, поэтому возвращаем 0
        # (его всё равно выбросит вызывающий через pop temp 0).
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
    # ВЫРАЖЕНИЯ
    # ------------------------------------------------------------------

    def compile_expression(self):
        # Выражение это:  слагаемое (знак слагаемое)*
        # Пример:  a + b * 2
        #
        # Порядок такой: левый операнд, правый операнд, потом операция.
        #   a + b   даёт:   push a, push b, add
        # Это называется "постфиксная запись".
        #
        # Если операций несколько, цикл повторяется:
        #   a + b * 2   даёт:   push a, push b, add, push 2, call Math.multiply
        # (то есть (a + b) * 2: приоритетов в Jack нет).
        self.compile_term()

        while self.current() in OPERATIONS:
            operator = self.consume()
            self.compile_term()
            self.emit(OPERATIONS[operator])


    def compile_term(self):
        # "Слагаемое" это самый маленький кусочек выражения:
        # число, переменная, вызов, выражение в скобках...
        # Смотрим на токен и решаем, что это.
        token = self.current()

        if token is None:
            raise SyntaxError('Ожидалось выражение')

        if token.isdigit():
            # Число:  5  ->  push constant 5
            self.consume()
            self.emit(f'push constant {token}')

        elif token.startswith('"'):
            raise SyntaxError('Строки в мини-компиляторе не реализованы (упражнение)')

        elif token == 'true':
            # true в Jack это -1, то есть все биты равны 1.
            # Получаем это так: not 0 = все биты единицы.
            self.consume()
            self.emit('push constant 0', 'not')

        elif token == 'false' or token == 'null':
            # false и null это просто 0.
            self.consume()
            self.emit('push constant 0')

        elif token == 'this':
            # this это адрес текущего объекта. Он лежит в pointer 0.
            self.consume()
            self.emit('push pointer 0')

        elif token == '(':
            # Скобки сами кода не порождают. Они только говорят:
            # "сначала посчитай то, что внутри".
            self.consume('(')
            self.compile_expression()
            self.consume(')')

        elif token == '-':
            # Унарный минус:  -x   ->   push x, neg
            self.consume('-')
            self.compile_term()
            self.emit('neg')

        elif token == '~':
            # Логическое НЕ:  ~x   ->   push x, not
            self.consume('~')
            self.compile_term()
            self.emit('not')

        elif token[0].isalpha() or token[0] == '_':
            # Токен это имя. Но что за имя? Понять можно только
            # по СЛЕДУЮЩЕМУ токену:
            #   имя(...)  или  имя.что-то(...)   это вызов подпрограммы
            #   имя[...]                         это массив
            #   всё остальное                    это обычная переменная
            next_token = self.peek()

            if next_token == '[':
                raise SyntaxError('Массивы в мини-компиляторе не реализованы (упражнение)')

            elif next_token == '(' or next_token == '.':
                self.compile_call()

            else:
                self.consume()

                # Обычная переменная: кладём её значение на стек.
                # Ищем в том же порядке, что и в compile_let.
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
        # Вызов подпрограммы бывает трёх видов:
        #
        #   1.  add(5)            метод ЭТОГО ЖЕ класса.
        #                         Объект тот же, что сейчас: this.
        #   2.  c.add(5)          метод объекта, лежащего в переменной c.
        #                         Объект кладём на стек первым аргументом.
        #   3.  Counter.twice(5)  функция или конструктор класса.
        #                         Объекта нет, класс указан прямо.
        #
        # В VM вызов выглядит так:   call Класс.имя ЧислоАргументов
        # Для методов (виды 1 и 2) объект тоже считается аргументом,
        # поэтому число аргументов на 1 больше, чем написано в скобках.
        #
        # Сначала кладём на стек все аргументы по порядку, потом call.
        name = self.consume()
        arg_count = 0

        if self.current() == '.':
            # Вид 2 или 3: есть точка.
            self.consume('.')
            subroutine = self.consume()

            # Что стоит перед точкой: переменная или имя класса?
            # Ищем в переменных. Нашли: это объект, вид 2.
            # Не нашли: это имя класса, вид 3.
            if name in self.local_vars:
                self.emit(f'push local {self.local_vars[name]}')        # объект: первый аргумент
                full_name = f'{self.sub_types[name]}.{subroutine}'      # класс берём из ТИПА переменной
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
                # Такой переменной нет, значит перед точкой имя класса.
                full_name = f'{name}.{subroutine}'

        else:
            # Вид 1: точки нет. Метод этого же класса,
            # объект это this (pointer 0).
            self.emit('push pointer 0')
            full_name = f'{self.class_name}.{name}'
            arg_count = 1

        # Теперь аргументы в скобках: каждый вычисляем и кладём на стек.
        self.consume('(')
        arg_count += self.compile_expression_list()
        self.consume(')')

        self.emit(f'call {full_name} {arg_count}')


    def compile_expression_list(self):
        # Список выражений через запятую:  (a, b + 1, 5)
        # Каждое выражение кладёт своё значение на стек.
        # Возвращает, сколько выражений было (это число аргументов).
        count = 0

        if self.current() == ')':
            return count        # список пуст

        while True:
            self.compile_expression()
            count += 1

            if self.current() != ',':
                break
            self.consume(',')

        return count


def main():
    # Берём текст программы: из файла (если его указали) или пример.
    if len(sys.argv) > 1:
        with open(sys.argv[1], 'r') as f:
            source = f.read()
    else:
        source = JACK_CODE

    comp = compiler(source)
    comp.compile_class()

    # Печатаем готовый VM-код по одной команде на строку.
    for line in comp.vm:
        print(line)


if __name__ == '__main__':
    main()
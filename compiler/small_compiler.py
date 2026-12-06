import re


# надо поиграться с ней расширять закреплять

JACK_CODE = """
class Simple {
    function int calculate() {
        var int x;

        let x = 2 + 3 + x;
    }
}
"""


class compiler:

    def __init__(self, source):
        self.tokens = re.findall(
            r"[A-Za-z_]\w*|[0-9]+|[{}()\[\].,;+\-=]",
            source
        )
        self.pos = 0
        self.vm = []

        self.class_name = ''

        self.local_vars = {}
        self.local_counts = 0


    def current(self):
        if self.pos >= len(self.tokens):
            return None
        return self.tokens[self.pos]


    def consume(self, expected=None):
        token = self.current()

        if token is None:
            raise SyntaxError('Неожиданный конец кода')

        if expected is not None and token != expected:
            raise SyntaxError(f'Ожидалось {expected}, получено {token}')

        self.pos += 1
        return token


    def emit(self, *commands):
        self.vm.extend(commands)


    # compile
    def compile_class(self):
        self.consume('class')
        self.class_name = self.consume()

        self.consume('{')


        while self.current() != '}':
            self.compile_function()


    def compile_function(self):
        self.consume('function')
        return_type = self.consume()
        function_name = self.consume()

        self.consume('(')
        self.consume(')')
        self.consume('{')

        self.local_vars = {}
        self.local_counts = 0

        while self.current() == 'var':
            self.compile_var()

        self.emit(f'function {self.class_name}.{function_name} {self.local_counts}')

        while self.current() != '}':
            if self.current() == 'let':
                self.compile_let()



    def compile_var(self):
        self.consume('var')
        var_type = self.consume()

        while True:
            name = self.consume()

            self.local_vars[name] = self.local_counts
            self.local_counts += 1

            if self.current() != ',':
                break
            self.consume(',')

        self.consume(';')


    def compile_let(self):
        self.consume('let')
        name = self.consume()
        self.consume('=')

        self.compile_expression()
        self.consume(';')

        if name not in self.local_vars:
            raise SyntaxError(f'Неизвестная переменная: {name}')

        index = self.local_vars[name]
        self.emit(f'pop local {index}')


    # service
    def compile_expression(self):
        self.compile_term()

        while self.current() in ['+']:
            operator = self.consume()
            self.compile_term()

            if operator == '+':
                self.emit('add')



    def compile_term(self):
        token = self.current()

        if token.isdigit():
            self.consume()
            self.emit(f'push constant {token}')
        elif token in self.local_vars:
            self.consume()
            index = self.local_vars[token]
            self.emit(f'push local {index}')



def main():
    comp = compiler(JACK_CODE)
    comp.compile_class()

    for line in comp.vm:
        print(line)


main()
import re


# надо поиграться с ней расширять закреплять

JACK_CODE = """
class Simple {

    function void square(int ay) {

        return ay + ay;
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
        self.local_count = 0

        self.argument_vars = {}
        self.argument_count = 0


        self.field_vars = {}
        self.field_count = 0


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

        while self.current() in ['field']:
            self.compile_class_var_dec()


        while self.current() in ['function']:
            self.compile_function()

    def compile_class_var_dec(self):
        self.consume('field')
        self.consume() # type

        while True:
            name = self.consume()
            self.field_vars[name] = self.field_count
            self.field_count += 1

            if self.current() != ',':
                break
            self.consume(',')
        self.consume(';')



    def compile_function(self):
        self.consume('function')
        return_type = self.consume()
        function_name = self.consume()

        self.consume('(')
        self.compile_parameters()
        self.consume(')')
        self.consume('{')

        self.local_vars = {}
        self.local_count = 0

        while self.current() == 'var':
            self.compile_var()

        self.emit(f'function {self.class_name}.{function_name} {self.local_count}')

        while self.current() != '}':
            if self.current() == 'let':
                self.compile_let()
            elif self.current() == 'return':
                self.compile_return()



    def compile_parameters(self):
        if self.current() == ')':
            return

        while self.current() != ')':
            kind = self.consume()
            name = self.consume()

            #todo


            if self.current() != ',':
                break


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


    def compile_return(self):
        self.consume('return')
        self.compile_expression()
        self.consume(';')

        self.emit('return')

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
        elif token in self.field_vars:
            self.consume()
            index = self.field_vars[token]
            self.emit(f'push this {index}')



def main():
    comp = compiler(JACK_CODE)
    comp.compile_class()

    for line in comp.vm:
        print(line)


main()

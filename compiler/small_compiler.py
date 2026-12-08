import re


# надо поиграться с ней расширять закреплять

JACK_CODE = """
class Simple {

    method void get_x() {
        let x = 2;
        let y = 1;
        return x;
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

        self.static_vars = {}
        self.static_count = 0


        self.current_function_kind = None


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

        while self.current() in ['field', 'static']:
            self.compile_class_var_dec()


        while self.current() in ['function', 'method']:
            self.compile_function()


    def compile_class_var_dec(self):
        var_kind = self.consume()
        self.consume() # type

        while True:
            name = self.consume()
            if var_kind == 'field':
                self.field_vars[name] = self.field_count
                self.field_count += 1
            elif var_kind == 'static':
                self.static_vars[name] = self.static_count
                self.static_count += 1

            if self.current() != ',':
                break

            self.consume(',')
        self.consume(';')



    def compile_function(self):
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

        self.emit(f'function {self.class_name}.{function_name} {self.local_count}')
        if function_kind == 'method':
            self.emit('push argument 0')
            self.emit('pop pointer 0')
        # add function_kind == constructor 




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


    def compile_let(self):
        self.consume('let')
        name = self.consume()
        self.consume('=')

        self.compile_expression()
        self.consume(';')

        if name in self.local_vars:
            index = self.local_vars[name]
            self.emit(f'pop local {index}')
        elif name in self.argument_vars:
            index = self.argument_vars[name]
            self.emit(f'pop argument {index}')
        elif self.current_function_kind == 'method' and name in self.field_vars:
            index = self.field_vars[name]
            self.emit(f'pop this {index}')
        elif name in self.static_vars:
            index = self.static_vars[name]
            self.emit(f'pop static {index}')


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
        elif token in self.argument_vars:
            self.consume()
            index = self.argument_vars[token]
            self.emit(f'push arguments {index}')
        elif token in self.field_vars and self.current_function_kind == 'method':
            self.consume()
            index = self.field_vars[token]
            self.emit(f'push this {index}')
        elif token in self.static_vars:
            self.consume()
            index = self.static_vars[token]
            self.emit(f'push static {index}')



def main():
    comp = compiler(JACK_CODE)
    comp.compile_class()

    for line in comp.vm:
        print(line)


main()

import re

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
        self.mark_tokens()
        print(self.marked_tokens)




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

    def compile(self):
        self.consume('keyword', 'class')
        self.class_name = self.consume('identifier')[1]

        self.consume('symbol', '{')
        while self.current()[0] == 'keyword' and self.current()[1] in ['field', 'static']:
            self.compile_class_var_dec()


    def compile_class_var_dec(self):
        print(self.current())
        self.consume('keyword')[1] # field static
        var_type = self.consume()[1]

        while True:
            pass



def main():
    c = compiler(JACK_CODE)
    c.compile()


main()
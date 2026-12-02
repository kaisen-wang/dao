from dataclasses import dataclass, field

from .opcodes import OpCode


@dataclass
class Instruction:
    opcode: OpCode
    operand: int | None = None
    line: int = 0
    column: int = 0
    # 声明语义务必带 True：VM 需要按 AST 的 Environment.define 语义检查重名
    define: bool = False


@dataclass
class CodeObject:
    name: str = ""
    instructions: list[Instruction] = field(default_factory=list)
    constants: list = field(default_factory=list)
    local_names: list[str] = field(default_factory=list)
    upvalue_names: list[str] = field(default_factory=list)
    child_codes: list["CodeObject"] = field(default_factory=list)
    stack_size: int = 0
    source: str = ""
    filename: str = ""
    # 编译期游标：emit 未显式指定列号时取此值；不参与 dataclass 的比较与 repr。
    current_column: int = field(default=0, compare=False, repr=False)

    def emit(self, opcode: OpCode, operand: int | None = None, line: int = 0,
             column: int | None = None, define: bool = False):
        if column is None:
            column = self.current_column
        if line == 0:
            # 编译器合成指令（如函数末尾的 LOAD_CONST/RETURN_VALUE）没有源码位置
            column = 0
        self.instructions.append(
            Instruction(opcode=opcode, operand=operand, line=line, column=column,
                        define=define)
        )
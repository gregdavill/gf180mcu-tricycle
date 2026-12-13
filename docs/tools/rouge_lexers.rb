# frozen_string_literal: true

require 'rouge'

module Rouge
  module Lexers
    class RiscV < RegexLexer
      title 'RISC-V assembly'
      desc 'RISC-V assembly (GNU as syntax, RV32IMC with Zicsr)'
      tag 'riscv'
      aliases 'riscv-asm', 'rv'
      filenames '*.S'
      mimetypes 'text/x-riscv-asm'

      def self.words(list)
        list.split.map { |w| Regexp.escape(w) }.join('|')
      end

      MNEMONICS = words(<<~L)
        lui auipc jal jalr beq bne blt bge bltu bgeu lb lh lw lbu lhu sb sh sw
        addi slti sltiu xori ori andi slli srli srai add sub sll slt sltu xor
        srl sra or and fence fence.i ecall ebreak mret sret uret wfi dret
        csrrw csrrs csrrc csrrwi csrrsi csrrci
        mul mulh mulhsu mulhu div divu rem remu
        nop li la mv not neg seqz snez sltz sgtz j jr ret call tail
        beqz bnez blez bgez bltz bgtz bgt ble bgtu bleu
        csrr csrw csrs csrc csrwi csrsi csrci
        lla lga zext.b zext.h zext.w sext.b sext.h sext.w
        lw.aq sw.rl
      L
      COMPRESSED = 'c\.(?:lwsp|swsp|lw|sw|jal|jalr|jr|j|beqz|bnez|li|lui|addi|' \
                   'addi16sp|addi4spn|slli|srli|srai|andi|mv|add|and|or|xor|sub|' \
                   'nop|ebreak)'
      REGISTERS = 'x(?:[12]?\d|3[01])|zero|ra|sp|gp|tp|fp|t[0-6]|s(?:1[01]|\d)|a[0-7]'
      CSRS = words(<<~L)
        mstatus misa medeleg mideleg mie mtvec mcounteren mscratch mepc mcause
        mtval mip mcycle mcycleh minstret minstreth mvendorid marchid mimpid
        mhartid mcountinhibit mtvt mnxti mintstatus mintthresh mscratchcsw
        mclicbase mtvec.base
        cycle cycleh instret instreth time timeh
        dcsr dpc dscratch0 dscratch1 tselect tdata1 tdata2 tdata3 tinfo
        tcontrol mcontext scontext
      L
      RELOCS = 'hi|lo|pcrel_hi|pcrel_lo|tprel_hi|tprel_lo|tprel_add|got_pcrel_hi|' \
               'tls_ie_pcrel_hi|tls_gd_pcrel_hi'

      state :root do
        rule %r/\n/, Text
        rule %r/[ \t\r\f]+/, Text
        rule %r/\\\n/, Str::Escape
        rule %r/^[ \t]*#[ \t]*(?:include|define|undef|if|ifdef|ifndef|elif|else|endif|pragma|error)\b.*$/,
             Comment::Preproc
        rule %r/#.*$/, Comment::Single
        rule %r(//.*$), Comment::Single
        rule %r(/\*), Comment::Multiline, :comment
        rule %r/^([ \t]*)([A-Za-z_.$][\w.$]*|\d+)([ \t]*)(:)/ do
          groups Text, Name::Label, Text, Punctuation
        end
        rule %r/\b\d+[bf]\b/, Name::Label
        rule %r/"/, Str::Double, :string
        rule %r/'(?:\\.|[^\\'])'/, Str::Char
        rule %r/%(?:#{RELOCS})\b/, Name::Decorator
        rule %r/\.L[\w.$]*/, Name::Label
        rule %r/\.[A-Za-z_]\w*/, Keyword::Pseudo
        rule %r/0[xX][0-9a-fA-F_]+/, Num::Hex
        rule %r/0[bB][01_]+/, Num::Bin
        rule %r/\d[\d_]*/, Num::Integer
        rule %r/\b(?:#{COMPRESSED}|#{MNEMONICS})(?![\w.])/, Keyword
        rule %r/\b(?:#{REGISTERS})\b/, Name::Builtin
        rule %r/\b(?:#{CSRS})(?![\w.])/, Name::Variable::Global
        rule %r/[A-Za-z_$][\w.$]*/, Name
        rule %r/[-+*\/%&|^~<>!=]+/, Operator
        rule %r/[(),;:.]/, Punctuation
        rule %r/./, Text
      end

      state :comment do
        rule %r(\*/), Comment::Multiline, :pop!
        rule %r/[^*]+/, Comment::Multiline
        rule %r/\*/, Comment::Multiline
      end

      state :string do
        rule %r/"/, Str::Double, :pop!
        rule %r/\\./, Str::Escape
        rule %r/[^"\\\n]+/, Str::Double
        rule %r/\n/, Error, :pop!
      end
    end

    class Psm < RegexLexer
      title 'PSM assembly'
      desc 'Assembly language of the PSM programmable state machine (src/psm/tools/psm/asm.py)'
      tag 'psm'
      aliases 'psm-asm'
      filenames '*.psm'
      mimetypes 'text/x-psm-asm'

      MNEMONICS = %w[jmp wait shift push pull mov set irq nop].freeze
      DIRECTIVES = %w[lane define wrap_target wrap].freeze
      OPERANDS = %w[pins pindirs x y osr isr pc null status irqf].freeze
      CONDS = '!?(?:osre|txe|pin|x|y)(?![\w-])|[xy]--|x!=y|rxf'
      MODIFIERS = %w[out in ddr edge noblock block if clr late set clear bswap].freeze

      state :root do
        rule %r/\n/, Text
        rule %r/[ \t\r]+/, Text
        rule %r/;.*$/, Comment::Single
        rule %r/^([ \t]*)([A-Za-z_]\w*)([ \t]*)(:)/ do
          groups Text, Name::Label, Text, Punctuation
        end
        rule %r/\.(?:#{DIRECTIVES.join('|')})\b/, Keyword::Pseudo, :operands
        rule %r/(?:#{MNEMONICS.join('|')})\b/i, Keyword, :operands
        rule %r/[A-Za-z_]\w*/, Name, :operands
      end

      state :operands do
        rule %r/\n/, Text, :pop!
        rule %r/[ \t\r]+/, Text
        rule %r/;.*$/, Comment::Single
        rule %r/(side)([ \t]*)(\()/ do
          groups Name::Decorator, Text, Punctuation
          push :side
        end
        rule %r/\[/, Name::Decorator, :delay
        rule %r/0[bB][01_]+/, Num::Bin
        rule %r/0[xX][0-9a-fA-F_]+/, Num::Hex
        rule %r/\d[\d_]*/, Num::Integer
        rule %r/::|~/, Operator
        rule %r/(?:w\d+|x(?:\d+|Y))\b/, Keyword::Type
        rule %r/(?:#{CONDS})/, Name::Builtin::Pseudo
        rule %r/(?:#{OPERANDS.join('|')})(?!\w)/, Name::Builtin
        rule %r/(?:#{MODIFIERS.join('|')})(?![\w])/, Keyword::Constant
        rule %r/[+]/, Operator
        rule %r/,/, Punctuation
        rule %r/[A-Za-z_]\w*/, Name
        rule %r/./, Text
      end

      state :side do
        rule %r/\)/, Punctuation, :pop!
        rule %r/[ \t]+/, Text
        rule %r/,/, Punctuation
        rule %r/=/, Operator
        rule %r/(?:N?CLK|[01])\b/, Name::Constant
        rule %r/[A-Za-z_]\w*/, Name::Attribute
        rule %r/\n/, Error, :pop!
      end

      state :delay do
        rule %r/\]/, Name::Decorator, :pop!
        rule %r/[ \t]+/, Text
        rule %r/0[xX][0-9a-fA-F_]+/, Num::Hex
        rule %r/\d[\d_]*/, Num::Integer
        rule %r/[A-Za-z_]\w*/, Name::Constant
        rule %r/\n/, Error, :pop!
      end
    end
  end
end

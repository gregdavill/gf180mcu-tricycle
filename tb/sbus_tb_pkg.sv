package sbus_tb_pkg;
  function automatic logic [11:0] upper(input logic [9:0] k);
    return {k, 2'b00} ^ 12'h5a5;
  endfunction

  function automatic logic [31:0] xorshift(input logic [31:0] s);
    logic [31:0] x;
    x = s ^ (s << 13);
    x = x ^ (x >> 17);
    return x ^ (x << 5);
  endfunction
endpackage

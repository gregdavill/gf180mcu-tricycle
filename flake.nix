{
  nixConfig = {
    extra-substituters = [
      "https://nix-cache.fossi-foundation.org"
    ];
    extra-trusted-public-keys = [
      "nix-cache.fossi-foundation.org:3+K59iFwXqKsL7BNu6Guy0v+uTlwsxYQxjspXzqLYQs="
    ];
  };

  inputs = {
    librelane.url = "github:librelane/librelane/3.1.0rc1";
  };

  outputs =
    {
      self,
      librelane,
      ...
    }:
    let
      nix-eda = librelane.inputs.nix-eda;
      devshell = librelane.inputs.devshell;
      nixpkgs = nix-eda.inputs.nixpkgs;
      lib = nixpkgs.lib;
    in
    {
      legacyPackages = nix-eda.forAllSystems (
        system:
        import nixpkgs {
          inherit system;
          overlays = [
            nix-eda.overlays.default
            devshell.overlays.default
            librelane.overlays.default
          ];
        }
      );

      packages = nix-eda.forAllSystems (system: {
        inherit (self.legacyPackages.${system}.python3.pkgs) ;
      });

      devShells = nix-eda.forAllSystems (
        system:
        let
          pkgs = (self.legacyPackages.${system});
          callPackage = lib.callPackageWith pkgs;
        in
        {
          default = pkgs.librelane-shell.override ({
            extra-packages = with pkgs; [
              gnumake
              gnugrep
              gawk

              iverilog
              verilator

              pkgsCross.riscv64-embedded.buildPackages.gcc
              pkgsCross.riscv64-embedded.buildPackages.gdb
              openocd

              gtkwave
              surfer
            ];

            extra-python-packages =
              ps:
              let
                wheel =
                  {
                    pname,
                    version,
                    hash,
                    dependencies,
                  }:
                  ps.buildPythonPackage {
                    inherit pname version dependencies;
                    format = "wheel";
                    dontCheckRuntimeDeps = true;
                    src = ps.fetchPypi {
                      inherit pname version hash;
                      format = "wheel";
                      dist = "py3";
                      python = "py3";
                    };
                  };
                peakrdl-python = wheel {
                  pname = "peakrdl_python";
                  version = "4.0.0";
                  hash = "sha256-vWhpnBdAp6jnhZNyp9oSBor9YpqfprEJZMYYFXPLlMM=";
                  dependencies = with ps; [
                    systemrdl-compiler
                    jinja2
                  ];
                };
                cocotb-coverage = wheel {
                  pname = "cocotb_coverage";
                  version = "2.0";
                  hash = "sha256-H2WhX3QxslS8tfWl0bRnbF6JkZVG3k+qpNv9qG+DAMs=";
                  dependencies = with ps; [
                    cocotb
                    python-constraint
                    pyyaml
                  ];
                };
                cocotbext-uart = wheel {
                  pname = "cocotbext_uart";
                  version = "0.1.4";
                  hash = "sha256-vnjyZkSXZaHLeHenM/eWu/2+SS5yBQUcTMQT4uDEcn8=";
                  dependencies = [ ps.cocotb ];
                };
                cocotbext-spi = wheel {
                  pname = "cocotbext_spi";
                  version = "0.6.2";
                  hash = "sha256-j4hZTUxCH/PbuzRGXvJiMANbrVqf6ISRiWW0Meg47e0=";
                  dependencies = [ ps.cocotb ];
                };
                cocotbext-i2c = wheel {
                  pname = "cocotbext_i2c";
                  version = "0.1.2";
                  hash = "sha256-1Q0cX4bAhBv6NFbQ3mcAurnOsdJsnmct/WN+ArxPhOI=";
                  dependencies = [ ps.cocotb ];
                };
              in
              with ps;
              [
                pillow
                systemrdl-compiler
                peakrdl-python
              ]
              ++ lib.optionals (ps ? cocotb) [
                cocotb
                cocotb-bus
                cocotb-coverage
                cocotbext-uart
                cocotbext-spi
                cocotbext-i2c
                pytest
              ];
          });
        }
      );
    };
}

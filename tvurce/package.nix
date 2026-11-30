# Golem Tvůrce pro Windows, macOS a Linux (křížově z Linuxu, jen standardní knihovna Go).
{ lib, stdenvNoCC, go, openssl }:

stdenvNoCC.mkDerivation {
  pname = "golem-tvurce";
  version = "0.2.0";
  src = lib.cleanSource ./.;

  nativeBuildInputs = [ go ];
  nativeCheckInputs = [ openssl ];

  buildPhase = ''
    runHook preBuild
    export HOME=$TMPDIR GOCACHE=$TMPDIR/go-cache GOPATH=$TMPDIR/go GOTOOLCHAIN=local GOPROXY=off
    # Bez sítě nejde stáhnout Go 1.22 pro Intel část macOS (viz build.sh) – použije se místní Go.
    export GO_INTEL_MAC=local
    patchShebangs build.sh
    ./build.sh $out
    runHook postBuild
  '';

  doCheck = true;
  checkPhase = ''
    runHook preCheck
    CGO_ENABLED=0 go test ./...
    runHook postCheck
  '';

  dontInstall = true;
  dontFixup = true;

  meta = {
    description = "Golem Tvůrce – vytvoří přenosný Golem OS na externí SSD";
    license = lib.licenses.mit;
  };
}

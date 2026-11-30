{ lib, python3Packages }:

let
  vosk = python3Packages.callPackage ./vosk.nix { };
in
python3Packages.buildPythonApplication {
  pname = "golem";
  version = "0.3.0";
  pyproject = true;

  src = lib.cleanSourceWith {
    src = lib.cleanSource ../agent;
    filter = path: type: baseNameOf path != "__pycache__" && !(lib.hasSuffix ".pyc" path);
  };

  build-system = [ python3Packages.setuptools ];
  dependencies = [ vosk ];

  # Testy běží při sestavení: bezpečnostní pravidla, smyčka agenta, protokol démona,
  # probouzecí slovo, výběr modelu podle hardwaru a první spuštění.
  checkPhase = ''
    runHook preCheck
    HOME=$TMPDIR python -m unittest discover -s tests -v
    runHook postCheck
  '';

  pythonImportsCheck = [ "golem.pruvodce" "golem.katalog" "golem.cli" "golem.daemon" "golem.helper" "golem.wake" "golem.hardware" "golem.firstboot" ];

  meta = {
    description = "Golem – lokální AI agent, který ovládá počítač a mluví česky";
    license = lib.licenses.mit;
    mainProgram = "golem";
    platforms = [ "x86_64-linux" ];
  };
}

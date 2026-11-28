{ lib, python3Packages }:

python3Packages.buildPythonApplication {
  pname = "golem";
  version = "0.1.0";
  pyproject = true;

  src = lib.cleanSource ../agent;

  build-system = [ python3Packages.setuptools ];

  # Testy běží při sestavení: bezpečnostní pravidla, smyčka agenta, protokol démona.
  checkPhase = ''
    runHook preCheck
    HOME=$TMPDIR python -m unittest discover -s tests -v
    runHook postCheck
  '';

  pythonImportsCheck = [ "golem.cli" "golem.daemon" "golem.helper" ];

  meta = {
    description = "Golem – lokální AI agent, který ovládá počítač a mluví česky";
    license = lib.licenses.mit;
    mainProgram = "golem";
    platforms = lib.platforms.linux;
  };
}

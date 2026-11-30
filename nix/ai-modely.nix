# Vestavěné modely: součást obrazu, aby Golem fungoval s AI hned po prvním startu, bez stahování.
# Větší modely si uživatel (nebo Golem na jeho pokyn) stáhne později. Vše je zamčené kontrolními součty.
#
# Obsah: jazykový model Ollamy (přesně to, co by stáhlo `ollama pull qwen3.5:2b`), rozpoznávání řeči
# whisper.cpp (small, kvantizace q5_1), český hlas Piper (Jirka) a malý model Vosk pro probouzecí slovo.
{ lib, pkgs }:

let
  ollamaRepo = "qwen3.5";
  ollamaTag = "2b";
  # Přesný manifest z registru Ollamy (otisky vrstev se kontrolují při stažení).
  manifestFile = ./ai/qwen3.5-2b.manifest.json;
  manifest = builtins.fromJSON (builtins.readFile manifestFile);
  hex = d: lib.removePrefix "sha256:" d;
  blob = l: pkgs.fetchurl {
    name = "ollama-${ollamaRepo}-${ollamaTag}-${builtins.substring 0 12 (hex l.digest)}";
    url = "https://registry.ollama.ai/v2/library/${ollamaRepo}/blobs/${l.digest}";
    sha256 = hex l.digest;
  };
  layers = [ manifest.config ] ++ manifest.layers;

  # Složka ve tvaru, který čte Ollama (manifests/ a blobs/); soubory se při startu propojí do jejího úložiště.
  ollamaModels = pkgs.runCommand "golem-ollama-${ollamaRepo}-${ollamaTag}" { } ''
    mkdir -p $out/blobs $out/manifests/registry.ollama.ai/library/${ollamaRepo}
    cp ${manifestFile} $out/manifests/registry.ollama.ai/library/${ollamaRepo}/${ollamaTag}
    ${lib.concatMapStringsSep "\n" (l: "ln -s ${blob l} $out/blobs/sha256-${hex l.digest}") layers}
  '';

  whisperModel = pkgs.fetchurl {
    name = "ggml-small-q5_1.bin";
    url = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q5_1.bin";
    hash = "sha256-roXkqTXXpWe9EC/lWvwWu1lb22GOEbL8dZG8CBIEEbs=";
  };

  piperVoiceName = "cs_CZ-jirka-medium";
  piperBase = "https://huggingface.co/rhasspy/piper-voices/resolve/main/cs/cs_CZ/jirka/medium/${piperVoiceName}";
  piperVoice = pkgs.runCommand "golem-piper-${piperVoiceName}" {
    onnx = pkgs.fetchurl {
      name = "${piperVoiceName}.onnx";
      url = "${piperBase}.onnx";
      hash = "sha256-m8C3a7jybh1UK/ftLOimx2RgWl9u3MdmO9Y30LaExdk=";
    };
    json = pkgs.fetchurl {
      name = "${piperVoiceName}.onnx.json";
      url = "${piperBase}.onnx.json";
      hash = "sha256-Dz4CpjGxwXtNa7L9p/ET1dUniMZJSIT043a0tvUM6h4=";
    };
  } ''
    mkdir -p $out
    cp $onnx $out/${piperVoiceName}.onnx
    cp $json $out/${piperVoiceName}.onnx.json
  '';

  voskName = "vosk-model-small-cs-0.4-rhasspy";
  voskModel = pkgs.runCommand "golem-${voskName}" {
    nativeBuildInputs = [ pkgs.unzip ];
    zip = pkgs.fetchurl {
      url = "https://alphacephei.com/vosk/models/${voskName}.zip";
      hash = "sha256-KHw7vvyK1ntKuWNu7O89YqzDcZmQd30D4ibbWn8Z+9o=";
    };
  } ''
    mkdir -p $out
    unzip -q $zip -d $out
    test -d $out/${voskName}
  '';
in
{
  inherit ollamaModels whisperModel piperVoice piperVoiceName voskModel voskName;
  bundledModel = "${ollamaRepo}:${ollamaTag}";
  whisperFile = "${whisperModel}";
  piperFile = "${piperVoice}/${piperVoiceName}.onnx";
  voskDir = "${voskModel}/${voskName}";
  # Všechno najednou (kontrola v CI: `nix build .#ai-modely`).
  all = pkgs.linkFarm "golem-ai-modely" [
    { name = "ollama"; path = ollamaModels; }
    { name = "whisper"; path = whisperModel; }
    { name = "piper"; path = piperVoice; }
    { name = "vosk"; path = voskModel; }
  ];
}

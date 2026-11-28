# Vosk – lehké offline rozpoznávání řeči (používá se jen pro probouzecí slovo „Golem“).
# V nixpkgs není, takže bereme oficiální binární wheel z PyPI.
{ lib, stdenv, buildPythonPackage, fetchurl, autoPatchelfHook, cffi, requests, tqdm, srt, websockets }:

buildPythonPackage rec {
  pname = "vosk";
  version = "0.3.45";
  format = "wheel";

  src = fetchurl {
    url = "https://files.pythonhosted.org/packages/py3/v/vosk/vosk-${version}-py3-none-manylinux_2_12_x86_64.manylinux2010_x86_64.whl";
    hash = "sha256-JeAlCTxDmdcnj1Q1aO2MxUYKw6S/SMI2c6zh4l0mYZ8=";
  };

  nativeBuildInputs = [ autoPatchelfHook ];
  buildInputs = [ stdenv.cc.cc.lib ];
  dependencies = [ cffi requests tqdm srt websockets ];

  pythonImportsCheck = [ "vosk" ];

  meta = {
    description = "Offline rozpoznávání řeči (Kaldi)";
    homepage = "https://alphacephei.com/vosk/";
    license = lib.licenses.asl20;
    platforms = [ "x86_64-linux" ];
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
}

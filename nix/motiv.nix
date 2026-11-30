# Vzhled Golem OS podle grafického manuálu 4.0 (nix/motiv/ = podklady, viz scripts/pripravit-motiv.py):
# barevná schémata Plasma, tapety, ikony, přihlašovací obrazovka SDDM a bootovací animace Plymouth.
{ pkgs, lib ? pkgs.lib }:

let
  motiv = ./motiv;
in
rec {
  # Schémata barev, tapety (balíčky Plasma), ikony, profil terminálu.
  branding = pkgs.runCommand "golem-branding-4.0" { } ''
    mkdir -p $out/share/color-schemes $out/share/golem-os $out/share/icons/hicolor/scalable/apps \
             $out/share/icons/hicolor/256x256/apps $out/share/icons/hicolor/64x64/apps $out/share/konsole
    cp ${motiv}/barvy/GolemObsidian.colors ${motiv}/barvy/GolemDaylight.colors $out/share/color-schemes/
    cp ${motiv}/barvy/tokens.json $out/share/golem-os/tokens.json
    cp ${motiv}/ikony/shem.svg $out/share/icons/hicolor/scalable/apps/golem-os.svg
    cp ${motiv}/ikony/golem-256.png $out/share/icons/hicolor/256x256/apps/golem-os.png
    cp ${motiv}/ikony/golem-64.png $out/share/icons/hicolor/64x64/apps/golem-os.png

    # Tapety jako balíčky Plasma (Wallpaper/Images): klidná (výchozí na slabších zařízeních) a Golem.
    wp() { # id název soubory…
      id=$1; name=$2; shift 2
      d=$out/share/wallpapers/$id
      mkdir -p $d/contents/images
      for f in "$@"; do cp "$f" $d/contents/images/$(basename "$f" | sed 's/^[a-z]*-//'); done
      cat > $d/metadata.json <<JSON
    {"KPackageStructure":"Wallpaper/Images","KPlugin":{"Id":"$id","Name":"$name","License":"LicenseRef-Project-Artwork","Authors":[{"Name":"Golem OS"}]}}
    JSON
    }
    wp org.golem.wallpaper "Golem OS" ${motiv}/tapety/golem-1920x1080.jpg ${motiv}/tapety/golem-2560x1440.jpg ${motiv}/tapety/golem-3840x2160.jpg
    wp org.golem.quiet "Golem OS – klidná" ${motiv}/tapety/quiet-1920x1080.png ${motiv}/tapety/quiet-3840x2160.png

    # Terminál (Konsole): písmo JetBrains Mono 11 a barvy podle manuálu; ANSI významy se nemění.
    cat > $out/share/konsole/GolemObsidian.colorscheme <<'EOF2'
    [Background]
    Color=9,13,18
    [Foreground]
    Color=227,237,245
    [Color0]
    Color=53,70,83
    [Color1]
    Color=255,135,146
    [Color2]
    Color=116,219,180
    [Color3]
    Color=242,198,109
    [Color4]
    Color=100,213,255
    [Color5]
    Color=198,161,255
    [Color6]
    Color=146,227,255
    [Color7]
    Color=227,237,245
    [General]
    Description=Golem Obsidian
    Opacity=1
    EOF2
    cat > $out/share/konsole/Golem.profile <<'EOF2'
    [Appearance]
    ColorScheme=GolemObsidian
    Font=JetBrains Mono,11,-1,5,50,0,0,0,0,0
    [General]
    Name=Golem
    Parent=FALLBACK/
    EOF2
  '';

  # Bootovací animace (Plymouth, modul script): Golem se probudí a pak jen dýchá.
  plymouthTheme = pkgs.runCommand "plymouth-theme-golem" { } ''
    d=$out/share/plymouth/themes/golem
    mkdir -p $d
    cp ${motiv}/plymouth/f*.png $d/
    cp ${./plymouth/golem.script} $d/golem.script
    sed "s,@out@,$out," ${./plymouth/golem.plymouth.in} > $d/golem.plymouth
  '';
  plymouthLogo = "${motiv}/plymouth/logo.png";

  # Přihlašovací obrazovka: Breeze SDDM s tapetou Golem (heslo zadává nativní PAM, ne motiv).
  sddmTheme = pkgs.runCommand "golem-sddm-theme" { } ''
    base=$(find ${pkgs.kdePackages.plasma-workspace}/share/sddm/themes -mindepth 1 -maxdepth 1 -name breeze | head -n1)
    if [ -z "$base" ]; then echo "Breeze motiv pro SDDM nenalezen v plasma-workspace"; exit 1; fi
    mkdir -p $out/share/sddm/themes
    cp -rL "$base" $out/share/sddm/themes/golem
    chmod -R u+w $out/share/sddm/themes/golem
    cp ${motiv}/tapety/golem-1920x1080.jpg $out/share/sddm/themes/golem/golem-prihlaseni.jpg
    cat > $out/share/sddm/themes/golem/theme.conf.user <<'EOF2'
    [General]
    type=image
    background=golem-prihlaseni.jpg
    EOF2
    if [ -f $out/share/sddm/themes/golem/metadata.desktop ]; then
      sed -i 's/^Name=.*/Name=Golem OS/' $out/share/sddm/themes/golem/metadata.desktop
    fi
  '';
}

#!/usr/bin/env bash
# instalar_gitfox.sh - GitHub CLI (gh) + GitLab CLI (glab) + menu "gitfox".
# Para tu PC de desarrollo. Se puede correr varias veces sin problema.
set -euo pipefail

ARCH="$(dpkg --print-architecture)"

echo "=== Paquetes base ==="
sudo apt update
sudo apt install -y git wget curl jq ca-certificates

echo "=== GitHub CLI (gh) ==="
if command -v gh >/dev/null 2>&1; then
    echo "gh ya está instalado: $(gh --version | head -1)"
else
    sudo mkdir -p -m 755 /etc/apt/keyrings
    wget -qO- https://cli.github.com/packages/githubcli-archive-keyring.gpg \
        | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg >/dev/null
    sudo chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg
    echo "deb [arch=${ARCH} signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
        | sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null
    sudo apt update
    sudo apt install -y gh
fi

echo "=== GitLab CLI (glab) ==="
instalar_glab() {
    # 1) Si el repositorio de la distro trae glab, es lo más simple (y se actualiza con apt).
    if apt-cache policy glab 2>/dev/null | grep -q 'Candidate: [0-9]'; then
        sudo apt install -y glab && return 0
    fi
    # 2) Si no, el .deb oficial de la última versión publicada en gitlab.com/gitlab-org/cli.
    case "$ARCH" in amd64|arm64) ;; *) echo "Arquitectura $ARCH no soportada."; return 1 ;; esac
    local json tag ver url tmp
    json="$(curl -fsSL --max-time 30 'https://gitlab.com/api/v4/projects/gitlab-org%2Fcli/releases?per_page=1')" || return 1
    tag="$(printf '%s' "$json" | jq -r '.[0].tag_name // empty')"
    [ -n "$tag" ] || return 1
    ver="${tag#v}"
    url="$(printf '%s' "$json" | jq -r --arg s "linux_${ARCH}.deb" \
        '[.[0].assets.links[]? | select(.name | endswith($s)) | .direct_asset_url][0] // empty')"
    [ -n "$url" ] || url="https://gitlab.com/gitlab-org/cli/-/releases/${tag}/downloads/glab_${ver}_linux_${ARCH}.deb"
    tmp="$(mktemp --suffix=.deb)"
    chmod 644 "$tmp"
    if ! curl -fsSL --max-time 180 "$url" -o "$tmp" || ! dpkg-deb --info "$tmp" >/dev/null 2>&1; then
        rm -f "$tmp"
        return 1
    fi
    sudo apt install -y "$tmp"
    rm -f "$tmp"
}
if command -v glab >/dev/null 2>&1; then
    echo "glab ya está instalado: $(glab --version | head -1)"
elif ! instalar_glab; then
    echo "AVISO: no pude instalar glab automáticamente."
    echo "       Bájalo a mano de https://gitlab.com/gitlab-org/cli/-/releases y corre: sudo apt install ./glab_*.deb"
    echo "       Mientras tanto, gh y el menú gitfox funcionan; GitLab se puede usar con git por SSH."
fi

echo "=== Menú 'gitfox' ==="
sudo tee /usr/local/bin/gitfox >/dev/null <<'GITFOX_EOF'
#!/usr/bin/env bash
# gitfox - consola Git de Eagle Fox (GitHub y GitLab)
# Carpeta de trabajo: la que pongas en GITFOX_DIR, o ~/Escritorio/eagle-fox, o la actual.
DIR_PROYECTO="${GITFOX_DIR:-$HOME/Escritorio/eagle-fox}"
[ -d "$DIR_PROYECTO" ] && cd "$DIR_PROYECTO"

pausa() { read -rp "Presiona Enter..." _; }
tiene() { command -v "$1" >/dev/null 2>&1 || { echo "Falta '$1'. Corre instalar_gitfox.sh"; return 1; }; }
en_repo() {
    git rev-parse --is-inside-work-tree >/dev/null 2>&1 \
        || { echo "Esta carpeta no es un repositorio git (opción 9 para cambiar de carpeta)."; return 1; }
}

# Nombres de archivo que casi nunca deben subirse a un repositorio.
PATRON_PELIGROSO='\.deb$|\.bak|\.funcionando|(^|/)\.env|\.pem$|\.key$|id_rsa|id_ed25519|\.kdbx$|(^|/)hosts\.yml$|token|secret|password|contrase'

commit_push() {
    en_repo || return 0
    echo "--- Rama: $(git branch --show-current) ---"
    git status -s
    local pendientes
    pendientes="$(git status --porcelain)"
    if [ -n "$pendientes" ]; then
        local candidatos peligrosos
        candidatos="$(git add -A --dry-run | sed "s/^add '\(.*\)'$/\1/")"
        peligrosos="$(printf '%s\n' "$candidatos" | grep -Ei "$PATRON_PELIGROSO" || true)"
        if [ -n "$peligrosos" ]; then
            echo
            echo "ALTO: estos archivos se subirían y parecen respaldos, paquetes o secretos:"
            printf '%s\n' "$peligrosos"
            echo "Agrégalos a .gitignore (o bórralos) y vuelve a intentar. No hice nada."
            return 0
        fi
        local msg
        read -rp "Mensaje del commit (vacío = cancelar): " msg
        [ -n "$msg" ] || { echo "Cancelado."; return 0; }
        git add -A && git commit -m "$msg" || { echo "El commit falló."; return 0; }
    else
        echo "No hay cambios nuevos. Se intentará subir los commits pendientes."
    fi
    if ! git remote | grep -q .; then
        echo "No hay remoto configurado. Crea el repo (opción 4 o 5) o usa:"
        echo "  git remote add origin URL"
        return 0
    fi
    local remoto="origin"
    git remote | grep -qx origin || remoto="$(git remote | head -1)"
    echo "Destino: $(git remote get-url "$remoto")"
    local ok
    read -rp "¿Subir a ese destino? [s/N]: " ok
    [ "$ok" = "s" ] || [ "$ok" = "S" ] || { echo "No se subió nada."; return 0; }
    git push -u "$remoto" HEAD
}

while true; do
    clear
    echo "=========================================="
    echo "   EAGLE FOX - CONSOLA GITHUB & GITLAB"
    echo "=========================================="
    echo "Directorio actual: $(pwd)"
    echo "------------------------------------------"
    echo "1) Estado de cuentas (GitHub y GitLab)"
    echo "2) Iniciar sesión en GitHub (gh auth login)"
    echo "3) Iniciar sesión en GitLab (glab auth login)"
    echo "4) Crear repo nuevo en GitHub"
    echo "5) Crear repo nuevo en GitLab"
    echo "6) Ver estado Git local (rama, remotos, cambios, últimos commits)"
    echo "7) Commit + Push (con revisión de archivos peligrosos)"
    echo "8) Abrir shell normal (escribir 'exit' para volver)"
    echo "9) Cambiar de carpeta"
    echo "0) Salir"
    echo "=========================================="
    read -rp "Elige una opción: " op
    case "$op" in
        1)
            echo "--- GITHUB ---"
            if tiene gh; then gh auth status || true; fi
            echo "--- GITLAB ---"
            if tiene glab; then glab auth status || true; fi
            pausa
            ;;
        2)
            echo "Consejo: elige HTTPS + inicio de sesión por navegador, o SSH. Nunca pegues tokens en chats."
            if tiene gh; then gh auth login && gh auth setup-git; fi
            pausa
            ;;
        3)
            echo "Consejo: elige SSH o el inicio de sesión por navegador. Nunca pegues tokens en chats."
            if tiene glab; then glab auth login; fi
            pausa
            ;;
        4)
            echo "Cuidado: si el proyecto no es público, elige 'Private'."
            if tiene gh; then gh repo create; fi
            pausa
            ;;
        5)
            echo "Cuidado: si el proyecto no es público, elige 'private'."
            if tiene glab; then glab repo create; fi
            pausa
            ;;
        6)
            if en_repo; then
                echo "Rama: $(git branch --show-current)"
                git remote -v
                echo "--- cambios ---"
                git status -s
                echo "--- últimos commits ---"
                git log --oneline -5
            fi
            pausa
            ;;
        7) commit_push; pausa ;;
        8) bash ;;
        9)
            read -rp "Ruta de la carpeta: " nueva
            nueva="${nueva/#\~/$HOME}"
            if [ -d "$nueva" ]; then cd "$nueva"; else echo "No existe esa carpeta."; sleep 1; fi
            ;;
        0) exit 0 ;;
        *) echo "Opción no válida"; sleep 1 ;;
    esac
done
GITFOX_EOF

sudo chmod +x /usr/local/bin/gitfox
echo "=== Listo. Abre la terminal de Eagle Fox y escribe: gitfox ==="

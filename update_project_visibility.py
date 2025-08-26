#!/usr/bin/env python3
"""
Atualiza a visibilidade de projetos no GitLab usando python-gitlab.

Funcionalidades:
- Lista todos os projetos com uma visibilidade de origem (ex.: internal)
- Opcionalmente altera para uma visibilidade de destino (ex.: private)
- Modo dry-run por padrão (não aplica mudanças a menos que --apply seja usado)
- Filtros de escopo: --owned e/ou --membership (ou tenta buscar todos que a API permitir)
- Controle simples de taxa com --delay entre atualizações

Variáveis de ambiente suportadas:
- GITLAB_URL       (ex.: https://gitlab.com ou https://gitlab.seu-dominio.com)
- GITLAB_TOKEN     (token de acesso pessoal com permissões adequadas)

Exemplos:
    Dry-run (apenas listar):
        python update_project_visibility.py --from-visibility internal

    Aplicar mudança para private:
        python update_project_visibility.py --from-visibility internal --to-visibility private --apply

    Informando URL e Token via CLI:
        python update_project_visibility.py \
            --gitlab-url https://gitlab.seu-dominio.com \
            --private-token <TOKEN> \
            --from-visibility internal --to-visibility private --apply

Requisitos:
    pip install -r requirements.txt
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Iterable, List, Tuple

try:
    import gitlab  # type: ignore
    from gitlab.exceptions import GitlabError  # type: ignore
except Exception as e:  # pragma: no cover
    print("Erro: python-gitlab não está instalado. Execute: pip install python-gitlab", file=sys.stderr)
    raise


VALID_VISIBILITIES = {"public", "internal", "private"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Lista e opcionalmente atualiza a visibilidade de projetos no GitLab.",
    )
    parser.add_argument(
        "--gitlab-url",
        default=os.environ.get("GITLAB_URL"),
        help="URL do GitLab (padrão: valor de GITLAB_URL)",
    )
    parser.add_argument(
        "--private-token",
        default=os.environ.get("GITLAB_TOKEN"),
        help="Token de acesso (padrão: valor de GITLAB_TOKEN)",
    )
    parser.add_argument(
        "--from-visibility",
        default="internal",
        choices=sorted(VALID_VISIBILITIES),
        help="Visibilidade de origem a procurar (padrão: internal)",
    )
    parser.add_argument(
        "--to-visibility",
        default="private",
        choices=sorted(VALID_VISIBILITIES),
        help="Visibilidade de destino para definir (padrão: private)",
    )
    parser.add_argument(
        "--owned",
        action="store_true",
        help="Limitar a projetos de sua propriedade (útil para contas não-admin)",
    )
    parser.add_argument(
        "--membership",
        action="store_true",
        help="Limitar a projetos onde você é membro (útil para contas não-admin)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Por padrão é dry-run. Use --apply para realmente atualizar os projetos.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Aguardar N segundos entre atualizações (padrão: 0.0)",
    )
    parser.add_argument(
        "--search",
        default=None,
        help="Texto de busca para reduzir o universo de projetos (opcional)",
    )
    parser.add_argument(
        "--per-page",
        type=int,
        default=100,
        help="Itens por página para paginação da API (padrão: 100)",
    )
    # TLS: permitir ignorar verificação de certificado para instâncias self-managed com autoassinado
    default_skip = str(os.environ.get("GITLAB_SKIP_TLS_VERIFY", "")).lower() in {"1", "true", "yes"}
    parser.add_argument(
        "--skip-tls-verify", "--insecure",
        action="store_true",
        default=default_skip,
        help="Ignorar verificação de certificado TLS/SSL (INSEGURO). Também pode usar GITLAB_SKIP_TLS_VERIFY=1",
    )
    return parser.parse_args()


def connect(url: str | None, token: str | None, *, skip_tls_verify: bool = False) -> "gitlab.Gitlab":
    if not url:
        print("Erro: informe --gitlab-url ou defina GITLAB_URL", file=sys.stderr)
        sys.exit(2)
    if not token:
        print("Erro: informe --private-token ou defina GITLAB_TOKEN", file=sys.stderr)
        sys.exit(2)
    if skip_tls_verify:
        print("AVISO: verificação de certificado TLS/SSL DESATIVADA (--skip-tls-verify). Use apenas em ambientes confiáveis.", file=sys.stderr)
    gl = gitlab.Gitlab(url, private_token=token, ssl_verify=not skip_tls_verify)
    # Testa a conexão (pode falhar se o token for inválido)
    gl.auth()
    return gl


def fetch_projects(gl: "gitlab.Gitlab", *, from_visibility: str, owned: bool, membership: bool, search: str | None, per_page: int) -> List["gitlab.v4.objects.Project"]:
    # Alguns servidores permitem filtrar por 'visibility' diretamente.
    list_kwargs = {
        "all": True,
        "per_page": per_page,
    }
    if search:
        list_kwargs["search"] = search
    if owned:
        list_kwargs["owned"] = True
    if membership:
        list_kwargs["membership"] = True

    # Tenta usar filtro de visibilidade via API; caso o servidor/escopo não permita,
    # cairemos para o filtro em memória.
    projects: List = []
    try:
        projects = gl.projects.list(visibility=from_visibility, **list_kwargs)  # type: ignore[arg-type]
    except GitlabError:
        projects = gl.projects.list(**list_kwargs)
        projects = [p for p in projects if getattr(p, "visibility", None) == from_visibility]
    return projects


def plan_changes(projects: Iterable["gitlab.v4.objects.Project"], from_visibility: str, to_visibility: str) -> Tuple[List[int], List[int]]:
    will_change_ids: List[int] = []
    skipped_ids: List[int] = []
    for p in projects:
        current = getattr(p, "visibility", None)
        if current == from_visibility and from_visibility != to_visibility:
            will_change_ids.append(p.id)
        else:
            skipped_ids.append(p.id)
    return will_change_ids, skipped_ids


def apply_updates(gl: "gitlab.Gitlab", project_ids: List[int], to_visibility: str, delay: float) -> Tuple[int, List[Tuple[int, str]]]:
    updated = 0
    errors: List[Tuple[int, str]] = []
    for pid in project_ids:
        try:
            proj = gl.projects.get(pid)
            # Use edit para alterar apenas o campo desejado
            proj.edit(visibility=to_visibility)
            updated += 1
            if delay > 0:
                time.sleep(delay)
        except GitlabError as e:  # falta permissão, protegidos por política, etc.
            errors.append((pid, str(e)))
        except Exception as e:
            errors.append((pid, str(e)))
    return updated, errors


def main() -> int:
    args = parse_args()

    if args.from_visibility == args.to_visibility:
        print("Nada a fazer: from-visibility é igual a to-visibility.")
        return 0

    if args.to_visibility not in VALID_VISIBILITIES:
        print(f"Visibilidade de destino inválida: {args.to_visibility}", file=sys.stderr)
        return 2

    try:
        gl = connect(
            args["gitlab_url"] if isinstance(args, dict) else args.gitlab_url,
            args["private_token"] if isinstance(args, dict) else args.private_token,
            skip_tls_verify=(args.get("skip_tls_verify") if isinstance(args, dict) else args.skip_tls_verify),
        )
    except GitlabError as e:
        print(f"Falha na autenticação/ conexão com GitLab: {e}", file=sys.stderr)
        return 2

    print(f"Buscando projetos com visibilidade '{args.from_visibility}' ...")
    try:
        projects = fetch_projects(
            gl,
            from_visibility=args.from_visibility,
            owned=args.owned,
            membership=args.membership,
            search=args.search,
            per_page=args.per_page,
        )
    except GitlabError as e:
        print(f"Erro ao listar projetos: {e}", file=sys.stderr)
        return 2

    if not projects:
        print("Nenhum projeto encontrado com o critério informado.")
        return 0

    will_change_ids, skipped_ids = plan_changes(projects, args.from_visibility, args.to_visibility)

    print(f"Projetos encontrados: {len(projects)}")
    print(f"Projetos a atualizar de {args.from_visibility} -> {args.to_visibility}: {len(will_change_ids)}")

    # Mostrar lista resumida
    for p in projects:
        mark = "CHANGE" if p.id in will_change_ids else "SKIP"
        namespace = getattr(p, "path_with_namespace", f"id:{p.id}")
        print(f"[{mark}] {namespace} (id={p.id}) visibility={getattr(p, 'visibility', '?')}")

    if not will_change_ids:
        print("Não há alterações a aplicar.")
        return 0

    if not args.apply:
        print("Dry-run: nenhuma mudança aplicada. Use --apply para efetivar as alterações.")
        return 0

    print("Aplicando alterações...")
    updated_count, errors = apply_updates(gl, will_change_ids, args.to_visibility, args.delay)

    print(f"Atualizações concluídas: {updated_count} sucesso(s), {len(errors)} erro(s)")
    if errors:
        print("Erros:")
        for pid, msg in errors:
            print(f" - id={pid}: {msg}")

    # Código de saída não-zero se houve erros ao aplicar
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())

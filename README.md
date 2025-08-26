# GitLab Project Visibility Updater

Script em Python que lista projetos com uma visibilidade específica (ex.: `internal`) e opcionalmente altera para outra (ex.: `private`), usando a biblioteca `python-gitlab`.

## Requisitos

- Python 3.8+
- Dependências:

```
pip install -r requirements.txt
```

## Variáveis de ambiente

- `GITLAB_URL`   – URL do seu GitLab (ex.: `https://gitlab.com` ou `https://gitlab.seu-dominio.com`)
- `GITLAB_TOKEN` – Token de acesso pessoal com permissões para listar/editar projetos (para alterar visibilidade, normalmente é necessário ser dono, mantenedor ou administrador)

Você também pode informar esses valores via argumentos CLI.

## Uso

Dry-run (apenas listar os projetos `internal`):

```
python update_project_visibility.py --from-visibility internal
```

Aplicar a mudança de `internal` para `private`:

```
python update_project_visibility.py --from-visibility internal --to-visibility private --apply
```

Informando URL e token via argumentos:

```
python update_project_visibility.py \
  --gitlab-url https://gitlab.seu-dominio.com \
  --private-token <TOKEN> \
  --from-visibility internal --to-visibility private --apply
```

Filtrando escopo (útil para contas não-admin):

- `--owned`       – somente projetos de sua propriedade
- `--membership`  – somente projetos em que você é membro

Exemplo com busca por texto para reduzir o universo de projetos:

```
python update_project_visibility.py --from-visibility internal --search meu-grupo --apply
```

Aguardando entre atualizações (para evitar gatilhos de rate limit):

```
python update_project_visibility.py --from-visibility internal --apply --delay 0.5
```

## Saída

O script exibirá um resumo com a quantidade de projetos encontrados, quantos serão atualizados e listará cada projeto com uma marca:

- `[CHANGE]` – será atualizado
- `[SKIP]`   – será ignorado (já tem a visibilidade desejada ou não corresponde ao filtro)

No modo `--apply`, ao final mostrará o total de sucessos e erros.

## Observações

- Para listar e alterar todos os projetos de uma instância, geralmente é necessário um token de administrador.
- Caso o servidor não aceite o filtro `visibility` na listagem, o script faz um filtro em memória.
- Alterações de visibilidade podem ser bloqueadas por políticas de grupo/instância; nesses casos, os erros aparecerão no final.
- Instâncias self-managed com certificado autoassinado: use `--skip-tls-verify` (ou `--insecure`) para ignorar a verificação de certificado TLS/SSL. Alternativamente, defina `GITLAB_SKIP_TLS_VERIFY=1`. AVISO: isto é inseguro — utilize apenas em ambientes confiáveis.

<div align="center">

# Planner-Py

App Desktop, offline-first, de organização e planejamento pessoal com foco em interconectividade e produtividade.

[Funcionalidades](#funcionalidades) | [Instalação](#instalação) | [Roadmap](#roadmap)

Ferramentas:

![Python](https://img.shields.io/badge/Python_3.14-blue?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-white?style=for-the-badge&logo=flask)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-red?style=for-the-badge)
![PyWebView](https://img.shields.io/badge/PyWebView-darkslategray?style=for-the-badge)
![Bootstrap](https://img.shields.io/badge/Bootstrap-purple?style=for-the-badge&logo=bootstrap&logoColor=white)

Detalhes:

![Version](https://img.shields.io/badge/version-0.2.0-grey?style=flat&color=darkgrey)
![Stars](https://img.shields.io/github/stars/NycolasGarcia/Planner-Py?style=flat&color=darkgrey)
![Repo Views](https://komarev.com/ghpvc/?username=NycolasGarcia&repo=Planner-Py&color=lightgrey)

Suporte:

![Windows](https://custom-icon-badges.demolab.com/badge/Windows-blue?logo=windows11&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-white?logo=linux&logoColor=black)

</div>

## Nosso Objetivo

Criar um planejador pessoal **local, multi-plataforma e altamente interconectado**, com três pilares centrais:

- **Interconectividade:** Objetos do app podem ser relacionados
- **Produtividade:** Ferramenta que te ajuda a organizar projetos, definir prioridades e estabelecer sessões de foco
- **Customização e Liberdade:** banco local, sem dependência de cloud ou internet

## Nosso Workflow

```mermaid
graph LR
    A[Projetos] --> B[Tarefas] --> C[Eventos]
    A & B & C --> D[Notas]
```

## Funcionalidades

### Interconectividade

<details>
<summary><strong>Projetos</strong></summary>

- Usando da metodologia Kanban, podemos criar projetos
- Projetos contam com colunas que descrevem as etapas atuais
- Cards representam milestones desse projeto, e podem ter suas próprias subtarefas!
- É possível atrelar um prazo aos seus projetos, tornando-os mais urgentes
- Ao anexar uma nota, você pode registrar e documentar referências
- Tudo do projeto numa tela só: o kanban, as **Tarefas** e as **Notas** lado a lado
- **Tarefas:** escolha a lista de qualquer cartão, acompanhe o progresso e crie, conclua ou reordene tarefas sem sair do board, com as listas mais urgentes (Eisenhower) no topo
- **Notas:** filtre por projeto ou por coluna, cada nota na cor da etapa em que está, e edite ali mesmo
	
> **W.I.P**

</details>

<details>
<summary><strong>Tarefas</strong></summary>

- Tarefas podem ser criadas, ordenadas ou concluidas
- Tarefas que podem ser integradas a um projeto, quebrando grandes etapas em estruturas claras
- Ao receber um prazo, tarefas criam um evento, este, pode ser recorrênte ou durar multiplos dias
- Conectar tarefas a uma nota permite visualizar e documentar referencias fácilmente
- Permite a busca por Lista de Tarefas, ou tasks individuais

</details>

<details>
<summary><strong>Eventos</strong></summary>

- Função de Calendário e Agenda
- Permite criar compromissos, estender sua duração e até gerar recorrência
- Eventos podem ser criados como prazos de tarefas e projetos.
- Permite Busca global por mês e título 

</details>

<details>
<summary><strong>Notas</strong></summary>

- Editor Markdown que permite criar pastas e notas
- Funções de Destaque incluem Auto-save, Ordenação, Download e Upload de arquivos
- Diagramas Mermaid e blocos de código com realce de sintaxe
- Permite Busca global por pasta, título ou trecho do documento

</details>

<details>
<summary><strong>Graph</strong></summary>

- Mapa visual de como os objetos do app se relacionam
- Permite ver todos os objetos relacionados, projetos, tasks, eventos e notas em um mapa navegável

	> **W.I.P**

</details>

### Produtividade

<details>
<summary><strong>Pesquisa</strong></summary>

- Barra de pesquisa global acessível de qualquer tela
- Busca Notas, Eventos e Tarefas num só lugar
- Formato pensado pra crescer: cada módulo novo entra como uma seção a mais no mesmo resultado

> **W.I.P**
	
</details>

<details>
<summary><strong>Priorização</strong></summary>

- Matriz de Eisenhower dentro de Tarefas: arraste suas listas para Fazer, Agendar, Delegar ou Deletar
- A prioridade aparece em toda a ferramenta, da lista ao card do projeto
- Filtre a barra lateral por prioridade e veja primeiro o que está atrasado

</details>

<details>
<summary><strong>Foco</strong></summary>

- Timer Pomodoro com ciclos configuráveis: trabalho, descanso curto e descanso longo
- Alarme sonoro e notificação do sistema ao fim de cada fase
- Contador de ciclos completados e indicador de fase atual
- Anel de progresso na barra lateral para acompanhar o timer de qualquer aba
- Fechou o app? O timer continua de onde parou

</details>

<details>
<summary><strong>Dashboard</strong></summary>

- Tela inicial com o seu dia: eventos de hoje, pendências e prazos da semana
- Conclua tarefas direto do Dashboard, sem abrir a lista
- Acompanhe o ritmo das tarefas concluídas nos últimos 7 dias
- Acesso rápido aos projetos fixados e às notas recentes

</details>

<details>
<summary><strong>Lixeira</strong></summary>

- Nada some por um clique errado: notas, pastas, eventos, listas e projetos vão pra Lixeira e voltam exatamente pro lugar de onde saíram
- "Desfazer" na hora, logo depois de excluir
- Excluiu algo ligado a outras coisas? Você escolhe, item a item, o que vai junto e o que fica, e os vínculos voltam ao restaurar
- Aba própria (Ctrl+0) com filtro por tipo e busca; os itens também aparecem dentro de cada aba
- Você decide por quantos dias os itens ficam guardados, ou se ficam pra sempre

</details>

### Customização

<details>
<summary><strong>Visuais</strong></summary>

- Tema claro e escuro, 
-	Cor de Destaque
- Fonte do app padrão, serifada ou monoespaçada
- Ícone e cor individual por objeto (mais de 2.000 ícones)

</details>

<details>
<summary><strong>Comportamentos</strong></summary>

- Configurações de janela (resolução e orientação)
- Preferências dedicadas por módulo que permitem customizar o comportamentos individuais

</details>

<details>
<summary><strong>Portabilidade</strong></summary>

- Reset para preferências base
- 	Export e import de cofre *db entre máquinas

> **W.I.P**

</details>

<details>
<summary><strong>Perfis (Vaults)</strong></summary>

- Ferramenta que permite criar múltiplos cofred *.db e armazenar informações de acordo com o seu perfil
- Cofres podem ser protegidos por senha, requisitando ao entrar, gravar ou deletar 

> **W.I.P**

</details>

## Roadmap

- [ ] Interconectividade
    - [x] Notas
    - [x] Tasks
    - [x] Events
    - [x] Projects
    - [ ] Graph

- [ ] Customização e Liberdade
    - [ ] Import/Export
    - [x] Customização
    - [x] Atalhos de teclado editáveis
    - [ ] Vaults

- [x] Produtividade
    - [x] Eisenhower Matrix
    - [x] Pomodoro
    - [x] Dashboard
    - [x] Multitarefa (painéis laterais)
    - [x] Lixeira


## Suporte

- [x] Linux
- [x] Windows
- [ ] Mac
- [ ] Android


## Stack

<div align="center">

| Camada | Ferramentas |
|-|-|
| Back-End | Python 3.14 · Flask 3.1.3 · SQLAlchemy 2.1.10 |
| Banco de Dados | SQLite local (`planner.db`) |
| Desktop | PyWebView 6.2.1 · Edge WebView2 (Windows) · Qt 6.12 (Linux) · desktop-notifier 6.3.0 (avisos nativos) |
| Front-End | Bootstrap 5.3.8 · Bootstrap Icons 1.13.1 · Jinja2 3.1.6 |
| Extras | FullCalendar 6.1.19 · EasyMDE 2.21.0 · marked 15.0.12 · DOMPurify 3.2.3 · Mermaid · highlight.js 11.9.0 · SortableJS 1.15.6 (todos offline) |

</div>

## Instalação

### Requisitos

- **Python 3.14**
- **Windows** 10 ou 11 (a janela usa o Edge WebView2, que já vem no sistema)
- **Linux** com glibc 2.34 ou mais novo (Ubuntu 22.04, Debian 12, Fedora 35 ou superiores)

### Passo a passo

```bash
# Clone o repositório
git clone https://github.com/NycolasGarcia/Planner-Py.git

# Entre na pasta
cd Planner-Py

# Crie o ambiente virtual
py -3.14 -m venv venv        # Linux: python3.14 -m venv venv

# Ative o ambiente
venv\Scripts\activate       # Linux: source venv/bin/activate

# Instale as dependências
pip install -r requirements.txt

# Execute
py app.py
```

> **Sem terminal:** abra a pasta `Planner-Py/dist` e execute o `boot.py` como programa.
> Ele cria o ambiente no Python 3.14, instala o que faltar e abre o app. Funciona no Windows e no Linux.

## Estrutura do Projeto

```
Planner-Py/
│
├── app.py                       # Entrada: Flask + PyWebView
├── requirements.txt             # Dependências, todas com versão fixa
├── .python-version              # Versão do Python da venv (3.14)
│
├── dist/
│   └── boot.py                  # Launcher (cria venv, instala deps, abre sem terminal)
│
├── db/
│   ├── base.py                  # DeclarativeBase
│   ├── database.py              # Engine + SessionLocal
│   └── init_db.py               # Criação das tabelas + migrações
│
├── models/                      # ORM models (um arquivo por entidade)
│   ├── note.py · note_folder.py
│   ├── event.py
│   ├── project.py · project_column.py · project_card.py
│   ├── task_list.py · task.py
│   └── settings.py
│
├── routes/                      # Flask blueprints (um arquivo por módulo)
├── services/                    # Regras compartilhadas (recorrência de eventos)
├── tests/                       # Testes automatizados (banco temporário)
│
├── templates/
│   ├── common/                  # base.html, header, aside
│   │   └── modals/              # search_bar, icon_picker, color_picker, folder_picker, changelog
│   └── *.html                   # Uma página por módulo
│
└── static/
    ├── bootstrap/                # Bootstrap 5.3.8 (offline)
    ├── bootstrap-icons-1.13.1/   # Bootstrap Icons (offline)
    ├── easymde/                  # Editor Markdown de Notas (offline)
    ├── fullcalendar/              # Calendário de Eventos (offline)
    ├── highlight/                 # Syntax highlighting (offline)
    ├── mermaid/                   # Diagramas em blocos de código (offline)
    ├── dompurify/                 # Prévia de notas segura (offline)
    ├── sortablejs/                # Arrastar e soltar (offline)
    ├── aos/
    └── js/                        # Scripts do app (utils, editor de notas, atalhos, painéis)

```

## Contato

<div align="center">

| Plataforma | Link |
|------------|------|
| <img src="https://skills.syvixor.com/api/icons?i=linkedin" width="20"> LinkedIn | <a href="https://www.linkedin.com/in/NycolasAGRGarcia/" target="_blank">Acessar</a> |
| <img src="https://skills.syvixor.com/api/icons?i=github" width="20"> GitHub | <a href="https://github.com/NycolasGarcia" target="_blank">Acessar</a> |
| <img src="https://skills.syvixor.com/api/icons?i=gmail" width="20"> Gmail | <a href="mailto:nycolasagrg.work@gmail.com">Enviar</a> |
| <img src="https://skills.syvixor.com/api/icons?i=vercel" width="20"> Vercel | <a href="https://dev-nycolas-garcia.vercel.app/" target="_blank">Visitar</a> |

</div>

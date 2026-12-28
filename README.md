# Super Mario World (clone)

Clone simples em Python + Pygame da interface e da jogabilidade da fase 1 de
`super-mario-world-neat`, sem IA/NEAT, áudio, menus, dashboards ou persistência.

## Executar

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

A janela abre em 960x540 a 60 FPS, direto na fase 1.

## Controles

| Tecla | Ação |
| --- | --- |
| ← / → ou A / D | Andar |
| Espaço, ↑ ou W | Pular |
| Shift | Correr |
| F ou X | Bola de fogo (forma fire) |
| R | Reiniciar a fase |
| Esc ou P | Pausar |
| Enter | Reiniciar após fim de fase ou game over |

## Estrutura

- `main.py`: janela, entrada de teclado e loop principal.
- `game.py`: lógica (`Game`) e desenho (`Renderer`).
- `level1.json`: mapa da fase 1 (Sunny Meadows).
- `assets/`: imagens usadas pelo jogo.
- `requirements.txt`: Pygame.

## Controlando o Mario pelo seu código

`Game.step(Action(...), dt)` atualiza o jogo sem desenhar; `Renderer.draw(game)`
apenas desenha o estado atual. Para controlar o Mario externamente, crie um
`Action` e chame `game.step(action)` no seu loop, dispensando o teclado.

```python
from game import Action, Game, Renderer

game = Game()
game.step(Action(right=True, run=True, jump=True))
```

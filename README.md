# Super Mario World NEAT

A **neuroevolution** experiment: using the NEAT algorithm (NeuroEvolution of
Augmenting Topologies) so that a neural network learns on its own to get through
a platformer level. The game, built with Python and Pygame, is the training
environment.

> **Status:** work in progress. The game is the foundation; NEAT is the next step.

## How NEAT will work

1. Start with a population of simple neural networks.
2. Each network controls Mario for one attempt.
3. The network receives information from the game and chooses the actions.
4. Performance in the level becomes the score (fitness).
5. The best ones reproduce and mutate, changing weights and structure.
6. The cycle repeats every generation.

## Goals

- [ ] Read the game state (network inputs)
- [ ] Control Mario with the network (outputs)
- [ ] Define the fitness function
- [ ] Train over many generations
- [ ] Show the training on screen
- [ ] Complete level 1

## Training environment

The game logic is separate from drawing, so training can run without a window:

```python
from game import Action, Game

game = Game()
game.step(Action(right=True, run=True), 1 / 60)  # advance one frame
```

## Installation

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py                 # play manually
```

For training, also install `neat-python`:

```bash
pip install neat-python==2.0.0
```

## License

MIT (see `LICENSE`). Fan project, not affiliated with Nintendo.

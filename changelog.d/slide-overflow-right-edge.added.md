- **`check-slide-overflow` also reports content that runs past a slide's right edge**
  ([gha#2879](https://github.com/Morrison-Lab/gha/issues/2879)).
  It measured only how tall a slide is, so a formula wider than the slide passed.
  With a baseline, it reports only a slide that newly runs past the edge or runs past it by `growth` pixels more.

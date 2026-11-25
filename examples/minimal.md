---
title: When can I drink my tea?
subtitle: A minimal formulalens example. The readings are made up.
date: 2026-11-25
---

## 1. Model

Tea poured at $t = 0$ cools towards the temperature of the room, $T_a$, at a rate proportional
to the gap between the two (Newton's law of cooling). With a cooling rate $k$ and a temperature
$T_0$ when poured,

$$
T(t) = T_a + (T_0 - T_a)\, \mathrm{e}^{-k t}.
$$

Taking logs turns this into a straight line: for readings $T_j$ taken at times $t_j$, the log
of the gap,

$$
y_j = \log(T_j - T_a),
$$

falls by $k$ per minute.

## 2. Fit

Six readings, in a room at $T_a = 21$ °C:

| reading | $t_j$ (minutes) | $T_j$ (°C) |
|--:|--:|--:|
| 1 | 0 | 89.7 |
| 2 | 3 | 83.4 |
| 3 | 6 | 76.6 |
| 4 | 9 | 71.5 |
| 5 | 12 | 66.1 |
| 6 | 15 | 62.0 |

A least-squares line through the points $(t_j, y_j)$ gives the cooling rate and the temperature
at pouring:

$$
\hat k = -\frac{\sum_{j=1}^{n} (t_j - \bar t)(y_j - \bar y)}{\sum_{j=1}^{n} (t_j - \bar t)^2} = 0.0348,
\qquad
\hat T_0 = T_a + \mathrm{e}^{\bar y + \hat k\, \bar t} = 89.8.
$$

## 3. Answer

The tea is pleasant to drink at $T_d = 60$ °C, which the fitted curve reaches after

$$
t_d = \frac{1}{\hat k} \log\frac{\hat T_0 - T_a}{T_d - T_a} = 16.3 \text{ minutes}.
$$

## Symbols

```notation
# Readings
index j: reading, $j = 1, \dots, n$
n: number of readings
    = 6
t[j]: minutes since the tea was poured
    data: made up, in the table of section 2
T[j]: temperature of the tea, in °C
    data: made up, in the table of section 2
T_a: temperature of the room, in °C
    data: made up: 21 °C

# Model
k: cooling rate, per minute
T_0: temperature of the tea when poured, in °C

# Fit
y[j]: log of the gap between tea and room
    = \log(T_j - T_a)
\bar t: mean time of the readings
    = \frac{1}{n} \sum_{j=1}^{n} t_j
\bar y: mean of $y$
    = \frac{1}{n} \sum_{j=1}^{n} y_j
\hat k: fitted cooling rate, per minute
    = -\frac{\sum_{j=1}^{n} (t_j - \bar t)(y_j - \bar y)}{\sum_{j=1}^{n} (t_j - \bar t)^2}
    note: minus the least-squares slope of $y$ on $t$
\hat T_0: fitted temperature at pouring, in °C
    = T_a + \mathrm{e}^{\bar y + \hat k\, \bar t}

# Answer
T_d: drinking temperature, in °C
    = 60
t_d: minutes until the tea is at $T_d$
    = \frac{1}{\hat k} \log\frac{\hat T_0 - T_a}{T_d - T_a}
```

---
layout: page
title: Group Science
permalink: /science/
---
{% include theme_explorer.html %}

<nav class="science-nav" aria-label="On this page">
  <a href="#gpus">GPUs for Science</a>
  <a href="#bayesian">Bayesian Inference &amp; Model Comparison</a>
  <a href="#methodology">Methodology</a>
  <a href="#software">Scientific Software</a>
  <a href="#talks">Talks</a>
</nav>

<div class="to-top-wrap">
<a class="to-top" href="#" aria-label="Back to top" hidden>↑ Back to top</a>
<script>
// Inside a <div> so the markdown processor leaves the script alone
(function () {
  var btn = document.querySelector('.to-top');
  if (!btn) return;
  var show = function () { btn.hidden = window.scrollY < 600; };
  window.addEventListener('scroll', show, {passive: true});
  show();
  btn.addEventListener('click', function (e) {
    e.preventDefault();
    var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({top: 0, behavior: still ? 'auto' : 'smooth'});
  });
})();
</script>
</div>

## GPUs for Science {#gpus}

GPU-native statistical methods accelerate astrophysical inference and enable systematic Bayesian model comparison at previously impractical scales. Benchmark figures for each project are given on the cards below.

<section class="feature-list">
  {% for item in site.data.science %}
    {% if item.area == "GPUs for Science" %}
      {% include science_card.html item=item %}
    {% endif %}
  {% endfor %}
</section>

## Bayesian Inference & Model Comparison {#bayesian}

Much of the group's inference still runs on CPU clusters. These nested-sampling algorithms, public databases and post-processing tools underpin the GPU work above and are used across cosmology and astrophysics.

<section class="feature-list">
  {% for item in site.data.science %}
    {% if item.area == "Bayesian Inference & Model Comparison" %}
      {% include science_card.html item=item %}
    {% endif %}
  {% endfor %}
</section>

## Methodology {#methodology}

<section class="feature-list">
  {% for item in site.data.science %}
    {% if item.area == "Methodology" %}
      {% include science_card.html item=item cta="Read more" %}
    {% endif %}
  {% endfor %}
</section>

## Scientific Software {#software}

Open-source packages developed in the group. Each bubble links to its paper or repository.

{% include software_bubbles.html %}

## Talks {#talks}

Slides from the talks that much of this page is drawn from, including the GPU speed-ups and the AI-for-science material.
- [Imperial Feb 2026: The New Scientific Method](https://github.com/williamjameshandley/talks/tree/imperial_2026)
- [Imperial Jan 2026: Two Revolutions](https://github.com/williamjameshandley/talks/tree/imperial_2026)
- [GAMBIT LLMBit Dec 2025: AI/ML Tools for Research](https://github.com/williamjameshandley/talks/tree/gambit_llmbit_2025)
- [Internal Lab Talk Jan 2026: Prompt to Context Engineering](https://github.com/handley-lab/internal-talks/tree/2026_new_year)
- [KICC AI Tools Jul 2025](https://github.com/williamjameshandley/talks/tree/kicc_ai_tools_2025)

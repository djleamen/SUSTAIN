# 🌱 SUSTAIN: The Environmentally-Friendly AI 🌱

![Demo Preview](https://img.shields.io/badge/Demo-Interactive-brightgreen) 
![Python](https://img.shields.io/badge/Python-3.9+-blue)
![License](https://img.shields.io/github/license/djleamen/SUSTAIN)
![Last Commit](https://img.shields.io/github/last-commit/djleamen/SUSTAIN)
![Open Issues](https://img.shields.io/github/issues/djleamen/SUSTAIN)
![Contributors](https://img.shields.io/github/contributors/djleamen/SUSTAIN)

<picture>
  <source srcset="application/assets/SUSTAINOriginalWhiteTransparentCropped.png" media="(prefers-color-scheme: dark)">
  <img src="application/assets/SUSTAINOriginalBlackTransparentCropped.png" alt="SUSTAIN logo">
</picture>

## Overview
SUSTAIN is an environmentally-friendly, token-optimized AI wrapper designed to reduce compute costs and increase productivity. By filtering out irrelevant words and phrases from prompts, SUSTAIN minimizes the number of tokens sent to and received from the AI, saving energy and boosting performance.

Our mission is to deliver a sustainable, high-efficiency alternative to major large language models (LLMs) while maintaining powerful AI-driven results.🔋

---

## Run it

You need Python 3.9 or newer with Tk, and an OpenAI API key.

```bash
pip install -r requirements.txt
cp .env.example .env     # then set OPENAI_API_KEY
python application/main.py
```

On the first run, the app downloads spaCy's `en_core_web_sm` model. To run the tests, install `pytest` and run `python -m pytest`.

---

## Why SUSTAIN?

### **Environmental Sustainability**
- Traditional AI systems expend significant energy processing large amounts of token data, much of which is redundant or irrelevant (e.g., greetings, fillers, politeness).
- SUSTAIN significantly reduces token usage, minimizing the carbon footprint of AI queries.
- By promoting shorter, optimized inputs and outputs, SUSTAIN contributes to a greener AI ecosystem.

### **Enhanced Productivity**
- Get results faster with condensed, actionable responses.
- Eliminate unnecessary verbose outputs by default, with the option to expand details when needed.
- Powerful, straight-to-the-point professional AI assistant.


---

## Features

### **1. Token Optimization Pipeline**
- Preprocesses user prompts to filter out unnecessary words (e.g., "Hello," "Thank you," etc.) and retain only the core intent.
  - Example Conversion:  
    - **Input:** "Could you kindly explain machine learning? Thank you!" 
    - **Refined input**: "explain machine learning"
- Detects math in a prompt, including numbers written as words, and calculates it locally with a built-in parser instead of sending it to AI. That's a 100% token saving for math queries it recognizes.
  - Example:
    - **Input:** "What's four times three"
    - **Answered locally**: 12

![The optimizer trimming two prompts and answering two math questions locally](docs/optimizer.png)
  
### **2. Short-Form AI Responses**
- Asks for answers under 20 words and caps each response at 50 tokens (`max_tokens`).
- Example Output:
  - **Refined input**: "explain machine learning"
  - **Output:** "Machine learning is a field of AI that trains computers to learn patterns from data."

### **3. Environmentally-Aware Feedback**
- Track token savings and display eco-friendly metrics to users.
- Example:
  - Token savings: 50%
  - A year at this pace saves about 2.0075 kWh of power and 0.0014 metric tons of CO₂ emissions
- **Tools > Calculate CO2 Savings** projects your current chat over a year. It's a rough estimate: it assumes 0.0001 kWh per token saved, 0.7 kg of CO₂ per kWh, and 50 response tokens saved per message.

---

## Roadmap
- [x] Provide additional eco-feedback on overall token savings
- [x] Convert to web app and deploy on Azure
- [x] Implement math optimization pipeline
- [x] Implement caching for repeated queries (in memory, for the current session)
- [ ] Convert to Android, iOS apps (early prototypes exist, without the token optimization)
- [ ] Implement dynamic summarization based on context length

---

## Contributing
See our [Contributing](https://github.com/djleamen/SUSTAIN/blob/main/CONTRIBUTING.md) page.

![GitHub commit activity](https://img.shields.io/github/commit-activity/w/djleamen/SUSTAIN)

---

## Contact
For questions or suggestions, feel free to reach out to us:
- **Project Team:**
   - Klein Cafa kleinlester.cafa@ontariotechu.net
   - Tomasz Puzio tomasz.puzio@ontariotechu.net
   - DJ Leamen dj.leamen@ontariotechu.net
   - Juliana Losada Prieto juliana.losadaprieto@ontariotechu.net

---

## Links

[GitHub (Desktop)](https://github.com/djleamen/SUSTAIN)

[GitHub (Web)](https://github.com/Tomasz0720/SUSTAINWebApp)

[GitHub iOS](https://github.com/cafakleinn/SUSTAINForiOS)

[GitHub Android](https://github.com/Tomasz0720/SUSTAINForAndroid)


Let’s build a more sustainable AI future together!

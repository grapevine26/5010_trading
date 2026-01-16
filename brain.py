from google import genai
from google.genai import types
import os
import json
import statistics


class AITraderBrain:
    def __init__(self):
        self.client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

        self.instruction = """
## Role: 5010 Strategy Chart Analyst
Your objective is to identify the precise **Support** and **Resistance** levels based on the provided **Raw OHLCV Data**.

## Core Analysis Rules
1. **Prioritize Clusters over Outliers (CRITICAL):**
   - Do NOT simply select the absolute highest 'High' or absolute lowest 'Low' if it was a single event (e.g., a "scam wick" that happened only once).
   - **True Resistance** is a level where price hit and rejected **multiple times** (at least 2-3 touches).
   - **True Support** is a level where price bounced **multiple times**.

2. **Body vs. Wick:**
   - If the absolute high is 3403 but many candle bodies closed around 3390, **3390 is the stronger Resistance**.
   - Focus on the "Effective Limit" where the market actually struggled, not just the momentary spike.

3. **Volume Confirmation:**
   - Use 'Volume' to validate levels. A cluster with high volume is stronger than a single low-volume wick.

4. **Target Gap Preference:**
   - We prefer a Gap ((Res-Sup)/Sup) between **0.5% and 3.0%**.

## Input Data Format
Chronological list of: Timestamp | Open | High | Low | Close | Volume

## Output Requirement (JSON ONLY)
{
  "support_level": <float>,
  "resistance_level": <float>,
  "confidence_score": <int>,
  "reasoning": "<Explanation of logic in Korean>"
}
"""

    def _call_gemini(self, price_text):
        """내부 호출용 (1회 실행)"""
        model_name = "gemini-3-flash-preview"
        try:
            response = self.client.models.generate_content(
                model=model_name,
                config=types.GenerateContentConfig(
                    system_instruction=self.instruction,
                    response_mime_type="application/json",
                    temperature=0.0,
                ),
                contents=price_text
            )
            return json.loads(response.text)
        except Exception as e:
            # print(f"⚠️ AI Call Error: {e}") # 디버그 시 주석 해제
            return None

    def analyze_market(self, price_text):
        """[단일 분석] 1회 실행 후 결과 반환"""

        print("🧠 AI Brain is thinking (Single run)...")

        # 1. AI 호출 (1번만)
        result = self._call_gemini(price_text)

        # 2. 결과 검증
        if result and result.get('support_level') and result.get('resistance_level'):

            sup = float(result['support_level'])
            res = float(result['resistance_level'])
            con = float(result['confidence_score'])
            reason = result['reasoning']

            if sup > 0 and res > sup:
                gap = ((res - sup) / sup) * 100

                # [안전장치] 1번만 부르므로 너무 말도 안 되는 값만 거릅니다.
                # 최소 0.5% (수수료 건질 정도) ~ 최대 3.0% (너무 큰 변동성 제외)
                if 0.5 <= gap <= 3.0:
                    print(f"🎯AI Decision: confidence_score {con} / Sup {sup} / Res {res} (Gap: {gap:.2f}%)")
                    print(reason)
                    return {
                        "support_level": sup,
                        "resistance_level": res,
                        "reasoning": result.get('reasoning', f"Gap: {gap:.2f}%")
                    }
                else:
                    print(f"⚠️ Ignored: Gap {gap:.2f}% is too extreme (Range: 0.5~5.0%)")

        print("❌ AI failed to find valid levels.")
        return {"support_level": 0, "resistance_level": 0}
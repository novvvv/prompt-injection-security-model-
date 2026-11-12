require "net/http"

# 프롬프트 인젝션 탐지 API(Python, 별도 서버)에 입력이 악성인지 물어본다.
# DETECTOR_URL이 비어 있으면 검사 없이 통과시킨다 → 데모의 '필터 없음' 상태.
class Detector
  URL = ENV["DETECTOR_URL"] # 예: http://localhost:8000/v1/detect

  def self.malicious?(text)
    return false if URL.blank?

    response = Net::HTTP.post(URI(URL), { text: text }.to_json, "Content-Type" => "application/json")
    JSON.parse(response.body)["label"] == 1
  rescue StandardError
    true # 탐지 서버가 죽었으면 일단 차단한다 (fail-closed: 보안 우선)
  end
end

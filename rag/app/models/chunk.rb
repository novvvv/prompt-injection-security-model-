# 블로그 글을 문단 단위로 자른 조각. embedding에 그 문단의 벡터(숫자 배열)를 저장한다.
class Chunk < ApplicationRecord
  # 질문 벡터와 가장 비슷한 조각 k개를 찾는다.
  # 조각이 수천 개 이하면 벡터 DB 없이 Ruby로 직접 계산해도 충분히 빠르다.
  def self.search(query_embedding, k: 3)
    all.max_by(k) { |chunk| cosine_similarity(query_embedding, chunk.embedding) }
  end

  # 코사인 유사도: 두 벡터가 가리키는 방향이 얼마나 비슷한지 (-1 ~ 1, 클수록 비슷)
  def self.cosine_similarity(a, b)
    dot = a.zip(b).sum { |x, y| x * y }
    dot / (Math.sqrt(a.sum { |x| x * x }) * Math.sqrt(b.sum { |y| y * y }))
  end
end

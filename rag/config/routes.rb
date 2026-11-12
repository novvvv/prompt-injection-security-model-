Rails.application.routes.draw do
  # 서버가 살아 있는지 확인용 (200이면 정상)
  get "up" => "rails/health#show", as: :rails_health_check

  post "chat" => "chat#create"                 # 질문 → 답변 (블로그가 부른다)
  post "documents/sync" => "documents#sync"    # 글 목록 → 검색 인덱스 새로 만들기
end

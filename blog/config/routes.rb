Rails.application.routes.draw do
  # 서버가 살아 있는지 확인용 (200이면 정상)
  get "up" => "rails/health#show", as: :rails_health_check

  # 블로그
  root "posts#index"                       # GET /           글 목록
  resources :posts, only: :show            # GET /posts/:id  글 하나

  # 챗봇
  get  "chat" => "chat#show", as: :chat    # 챗봇 화면
  post "chat" => "chat#create"             # 질문 → 답변 (JSON)
end

class ChatController < ApplicationController
  # /chat POST는 로그인 쿠키를 쓰지 않는 JSON API라서 CSRF 검사를 끈다 (curl로도 호출 가능)
  skip_forgery_protection only: :create

  # GET /chat   챗봇 화면
  def show
  end

  # POST /chat  요청 본문: { "question": "스터디 언제야?" }
  # 질문을 RAG 서버에 그대로 넘기고, 받은 답을 화면(chat.js)에 돌려준다
  def create
    render json: RagClient.chat(params.require(:question))
  rescue StandardError => error
    logger.error(error.message)
    render json: { blocked: false, answer: "챗봇 서버(rag)에 연결하지 못했어요. rag 서버가 켜져 있는지 확인해 주세요." },
           status: :service_unavailable
  end
end

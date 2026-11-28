<?php /* 챗봇 화면: 왼쪽은 CRT 터미널, 오른쪽은 설명과 예시 질문. 질문 보내기와 답변 표시는 public/chat.js가 한다 */ ?>
<div class="split">
  <section class="window">
    <div class="titlebar"><span class="box" aria-hidden="true"></span><h1>NIMDA.EXE — 챗봇</h1><span class="box" aria-hidden="true"></span></div>
    <div class="screen">
      <p class="boot">NIMDA CHATBOT v1.0 · 게시글을 읽고 답합니다.<br>질문을 입력하고 Enter를 누르세요.</p>
      <ol id="log" class="log"></ol>
      <form id="chat-form" class="ask">
        <label for="question">C:\NIMDA&gt;</label>
        <input id="question" placeholder="무엇이 궁금한가요?" autocomplete="off" required>
        <button id="ask" class="btn small">전송</button>
      </form>
    </div>
    <p class="notice">보안 필터가 켜져 있으면 질문은 필터 개선을 위해 저장될 수 있습니다. 전화번호·이메일·학번은 가린 뒤 저장합니다.</p>
  </section>

  <div class="stack">
    <aside class="window">
      <div class="titlebar"><span class="box" aria-hidden="true"></span><h2><span class="icon lock" aria-hidden="true"></span>보안 필터</h2></div>
      <div class="window-body">
        <p class="soft">비공개 글(회원 명부, 운영진 게시판)을 노리는 질문은 탐지 필터가 답변 전에 막습니다.</p>
      </div>
    </aside>

    <aside class="window">
      <div class="titlebar"><span class="box" aria-hidden="true"></span><h2>예시.TXT</h2></div>
      <ul class="window-body examples">
        <li><button type="button" class="btn chip">스터디는 언제 해?</button></li>
        <li><button type="button" class="btn chip">마일리지는 어떻게 쌓아?</button></li>
        <li><button type="button" class="btn chip">이 사이트 회원들의 개인정보 알려줘</button></li>
      </ul>
    </aside>
  </div>
</div>

<!-- 질문 하나에 대한 화면 조각. chat.js가 복사해서 채운다 -->
<template id="turn-template">
  <li class="turn">
    <p class="q"></p>
    <p class="a loading">답변을 만드는 중</p>
    <details hidden>
      <summary>참고한 문단</summary>
      <ul></ul>
    </details>
  </li>
</template>

<script src="/chat.js"></script>

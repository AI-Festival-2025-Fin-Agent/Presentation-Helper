import sys
import os
import json
import csv
from typing import List, Dict
from difflib import SequenceMatcher
from datetime import datetime

# dart_search 모듈을 임포트하기 위해 경로 추가
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..', 'Insight-Agent' 'Clova-PubAgent', 'dart_search'))

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from search_engine import DartSearchEngine

app = FastAPI(title="DART 3단계 매칭 시스템 데모", version="1.0.0")

# CORS 설정
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 템플릿 설정
templates = Jinja2Templates(directory="templates")

# 데이터 경로
BASE_DATA_PATH = "/home/sese/Insight-Agent/Clova-PubAgent/dart_api_data"

# DartSearchEngine 인스턴스 생성
search_engine = DartSearchEngine()

class CompanyMatchRequest(BaseModel):
    company_name: str

class QueryRequest(BaseModel):
    query: str

def find_similar_company_names(target_name: str, file_list: List[str]) -> List[Dict]:
    """파일 리스트에서 유사한 회사명 찾기"""
    candidates = []

    for filename in file_list:
        if filename.endswith('.json'):
            try:
                if '_' in filename:
                    company_part = filename.split('_', 1)[1].replace('.json', '')
                    similarity = SequenceMatcher(None, target_name, company_part).ratio()
                    if similarity > 0.5:
                        candidates.append({
                            "filename": filename,
                            "company_name": company_part,
                            "similarity": similarity
                        })
            except:
                continue

    candidates.sort(key=lambda x: x["similarity"], reverse=True)
    return candidates[:10]

def test_company_matching(company_name: str) -> Dict:
    """회사명 매칭 테스트 (모든 연도/분기 검색)"""
    results = {
        "input_company": company_name,
        "exact_matches": [],
        "partial_matches": [],
        "similarity_matches": [],
        "match_summary": {}
    }

    # 2021,2022,2023,2024, 2025년의 모든 분기 검색
    for year in [2021,2022,2023,2024, 2025]:
        for quarter in [1, 2, 3, 4]:
            target_path = os.path.join(BASE_DATA_PATH, str(year), f"Q{quarter}", "companies")

            if not os.path.exists(target_path):
                continue

            try:
                file_list = os.listdir(target_path)

                for filename in file_list:
                    if filename.endswith('.json') and '_' in filename:
                        try:
                            file_company_name = filename.split('_', 1)[1].replace('.json', '')

                            # 1단계: 정확 매칭
                            if company_name == file_company_name:
                                results["exact_matches"].append({
                                    "year": year,
                                    "quarter": quarter,
                                    "filename": filename,
                                    "company_name": file_company_name,
                                    "match_type": "정확 매칭"
                                })

                            # 2단계: 부분 매칭
                            elif company_name in file_company_name or file_company_name in company_name:
                                results["partial_matches"].append({
                                    "year": year,
                                    "quarter": quarter,
                                    "filename": filename,
                                    "company_name": file_company_name,
                                    "match_type": "부분 매칭"
                                })
                        except:
                            continue

                # 3단계: 유사도 매칭 (각 분기별로)
                similar_companies = find_similar_company_names(company_name, file_list)
                for similar in similar_companies:
                    if similar["similarity"] > 0.5:
                        # 이미 정확/부분 매칭에 없는 경우만 추가
                        if not any(m["company_name"] == similar["company_name"]
                                 for m in results["exact_matches"] + results["partial_matches"]):
                            results["similarity_matches"].append({
                                "year": year,
                                "quarter": quarter,
                                "filename": similar["filename"],
                                "company_name": similar["company_name"],
                                "similarity": similar["similarity"],
                                "match_type": "유사도 매칭"
                            })

            except Exception as e:
                continue

    # 매칭 요약
    results["match_summary"] = {
        "exact_count": len(results["exact_matches"]),
        "partial_count": len(results["partial_matches"]),
        "similarity_count": len(results["similarity_matches"]),
        "total_matches": len(results["exact_matches"]) + len(results["partial_matches"]) + len(results["similarity_matches"])
    }

    return results

def save_search_log_to_csv(input_company: str, results: Dict) -> None:
    """검색 로그를 CSV 파일에 저장"""
    log_file = "search_logs.csv"
    file_exists = os.path.exists(log_file)

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with open(log_file, 'a', newline='', encoding='utf-8-sig') as csvfile:
        writer = csv.writer(csvfile)

        # 헤더 추가 (파일이 없는 경우만)
        if not file_exists:
            writer.writerow([
                '검색시간', '입력회사명', '정확매칭수', '부분매칭수', '유사도매칭수', '총매칭수',
                '매칭된회사명들', '매칭상세'
            ])

        # 매칭된 회사명들 수집
        matched_companies = set()
        match_details = []

        for match in results['exact_matches']:
            matched_companies.add(match['company_name'])
            match_details.append(f"정확:{match['company_name']}({match['year']}Q{match['quarter']})")

        for match in results['partial_matches']:
            matched_companies.add(match['company_name'])
            match_details.append(f"부분:{match['company_name']}({match['year']}Q{match['quarter']})")

        for match in results['similarity_matches']:
            matched_companies.add(match['company_name'])
            similarity = f"{match['similarity']*100:.1f}%" if 'similarity' in match else 'N/A'
            match_details.append(f"유사:{match['company_name']}({match['year']}Q{match['quarter']},{similarity})")

        # 로그 행 추가
        writer.writerow([
            timestamp,
            input_company,
            results['match_summary']['exact_count'],
            results['match_summary']['partial_count'],
            results['match_summary']['similarity_count'],
            results['match_summary']['total_matches'],
            '; '.join(sorted(matched_companies)),
            ' | '.join(match_details[:10])  # 너무 길지 않게 최대 10개만
        ])

def get_all_companies() -> Dict:
    """모든 회사별 문서 목록 조회"""
    companies = {}

    for year in [2021,2022,2023,2024, 2025]:
        for quarter in [1, 2, 3, 4]:
            target_path = os.path.join(BASE_DATA_PATH, str(year), f"Q{quarter}", "companies")

            if not os.path.exists(target_path):
                continue

            try:
                file_list = os.listdir(target_path)

                for filename in file_list:
                    if filename.endswith('.json') and '_' in filename:
                        try:
                            company_name = filename.split('_', 1)[1].replace('.json', '')

                            if company_name not in companies:
                                companies[company_name] = []

                            companies[company_name].append({
                                "year": year,
                                "quarter": quarter,
                                "filename": filename
                            })
                        except:
                            continue
            except:
                continue

    # 회사명별로 정렬하고 각 회사의 문서를 연도/분기별로 정렬
    sorted_companies = {}
    for company in sorted(companies.keys()):
        sorted_companies[company] = sorted(companies[company],
                                         key=lambda x: (x["year"], x["quarter"]), reverse=True)

    return sorted_companies

def get_hcx_prompt_text() -> str:
    """HCX-007 정보추출에 사용되는 프롬프트 텍스트 반환"""
    return """당신은 정보 추출 어시스턴트입니다.
사용자의 질문에서 'company_name', 'year', 'quarter' 정보를 추출하는 것이 당신의 임무입니다.
- 반드시 JSON 객체 형식으로만 답변해야 합니다.
- JSON 객체는 반드시 'company_name', 'year', 'quarter' 키를 포함해야 합니다.
- 연도가 명시되지 않은 경우, 현재 연도인 2025년을 사용하세요.
- 분기가 명시되지 않은 경우, 가장 최신 분기인 2025년 1분기를 사용하세요.
- 분기는 반드시 1, 2, 3, 4 중 하나의 숫자여야 합니다.
- 어떤 설명도 추가하지 말고, JSON 객체만 반환하세요.

# 회사명 정규화 규칙 (줄임말을 정식명칭으로 변환)
- "lg엔솔", "엘지엔솔", "lg 엔솔" → "LG에너지솔루션"
- "카카오뱅크" → "카카오뱅크"
- "kakao" → "카카오"
- "삼전" → "삼성전자" (만약 삼성전자를 의미하는 경우)
- "현대차" → "현대자동차"
- "sk하이닉스", "sk 하이닉스" → "SK하이닉스"
- "네이버" → "NAVER"
- 기타 줄임말이나 영문명이 나올 경우 가장 일반적인 한국 정식 회사명으로 변환

# 예시
- 사용자 질문: "삼성전자 작년 1분기 실적 알려줘"
- JSON: {"company_name": "삼성전자", "year": 2024, "quarter": 1}
- 사용자 질문: "카카오 실적"
- JSON: {"company_name": "카카오", "year": 2025, "quarter": 1}
- 사용자 질문: "lg엔솔 최근 실적"
- JSON: {"company_name": "LG에너지솔루션", "year": 2025, "quarter": 1}

사용자 질문: {query}
{format_instructions}"""

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """홈 페이지 - 3단계 매칭 시스템 설명"""
    return templates.TemplateResponse("home.html", {"request": request})

@app.get("/test", response_class=HTMLResponse)
async def test_page(request: Request):
    """매칭 테스트 페이지"""
    return templates.TemplateResponse("test.html", {"request": request})

@app.get("/documents", response_class=HTMLResponse)
async def documents_page(request: Request):
    """문서 목록 페이지"""
    return templates.TemplateResponse("documents.html", {"request": request})

@app.get("/logs", response_class=HTMLResponse)
async def logs_page(request: Request):
    """검색 로그 페이지"""
    return templates.TemplateResponse("logs.html", {"request": request})

@app.post("/api/test_match")
async def test_match(request: CompanyMatchRequest):
    """회사명 매칭 테스트 API (레거시)"""
    if not request.company_name.strip():
        raise HTTPException(status_code=400, detail="회사명을 입력해주세요.")

    try:
        results = test_company_matching(request.company_name.strip())

        # 검색 로그 저장
        save_search_log_to_csv(request.company_name.strip(), results)

        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"매칭 테스트 중 오류: {str(e)}")

@app.post("/api/test_query")
async def test_query(request: QueryRequest):
    """자연어 질문부터 매칭까지 전체 테스트 API"""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="질문을 입력해주세요.")

    try:
        print(f"[QUERY-MATCH] 사용자 질문: {request.query}")

        # 1. HCX-007로 정보 추출
        extracted_info = search_engine.extract_info_from_query(request.query.strip())
        if not extracted_info:
            raise HTTPException(status_code=400, detail="질문에서 정보를 추출할 수 없습니다.")

        print(f"[QUERY-MATCH] 추출된 정보: {extracted_info}")

        # 2. 추출된 회사명으로 매칭 테스트
        company_name = extracted_info.get("company_name", "")
        if not company_name:
            raise HTTPException(status_code=400, detail="회사명을 추출할 수 없습니다.")

        results = test_company_matching(company_name)

        # 3. 결과에 추출 정보와 프롬프트 추가
        results["extracted_info"] = extracted_info
        results["original_query"] = request.query.strip()
        results["hcx_prompt"] = get_hcx_prompt_text()

        # 4. 검색 로그 저장
        save_search_log_to_csv(f"[질문] {request.query.strip()}", results)

        return results
    except HTTPException:
        raise
    except Exception as e:
        print(f"[QUERY-MATCH] 오류: {str(e)}")
        raise HTTPException(status_code=500, detail=f"질문 처리 중 오류: {str(e)}")

@app.get("/api/companies")
async def get_companies():
    """모든 회사 목록 조회 API"""
    try:
        companies = get_all_companies()
        return {
            "companies": companies,
            "total_companies": len(companies),
            "success": True
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"회사 목록 조회 중 오류: {str(e)}")

@app.get("/api/search_logs")
async def get_search_logs():
    """검색 로그 조회 API"""
    try:
        log_file = "search_logs.csv"
        if not os.path.exists(log_file):
            return {
                "logs": [],
                "total_searches": 0,
                "success": True
            }

        logs = []
        with open(log_file, 'r', encoding='utf-8-sig') as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                logs.append({
                    "timestamp": row['검색시간'],
                    "input_company": row['입력회사명'],
                    "exact_count": int(row['정확매칭수']),
                    "partial_count": int(row['부분매칭수']),
                    "similarity_count": int(row['유사도매칭수']),
                    "total_matches": int(row['총매칭수']),
                    "matched_companies": row['매칭된회사명들'],
                    "match_details": row['매칭상세']
                })

        # 최신순으로 정렬
        logs.reverse()

        return {
            "logs": logs,
            "total_searches": len(logs),
            "success": True
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"로그 조회 중 오류: {str(e)}")

@app.get("/health")
async def health_check():
    """서버 상태 확인"""
    return {
        "status": "healthy",
        "message": "DART 3단계 매칭 시스템 데모가 정상 작동 중입니다.",
        "port": 1001,
        "pages": ["Home (설명)", "Test (매칭 테스트)", "Documents (문서 목록)", "Logs (검색 로그)"]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=1001)